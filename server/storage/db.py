"""SQLite storage: users, messages, rooms, deliveries. Owner: M4."""

import hashlib
import hmac
import os
import sqlite3
import threading
import time

PBKDF2_ITERATIONS = 200_000


def _hash_password(password, salt):
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )


class Database:
    def __init__(self, path):
        # One connection shared by all client threads, one at a time.
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._create_tables()

    def _create_tables(self):
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY,
                    salt     BLOB NOT NULL,
                    pw_hash  BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    seq       INTEGER PRIMARY KEY AUTOINCREMENT,
                    id        TEXT NOT NULL UNIQUE,   -- sender-made id: duplicate guard
                    sender    TEXT NOT NULL,
                    recipient TEXT NOT NULL,          -- a username or a #room
                    text      TEXT NOT NULL,
                    ts        INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rooms (
                    name TEXT PRIMARY KEY
                );
                CREATE TABLE IF NOT EXISTS members (
                    room     TEXT NOT NULL,
                    username TEXT NOT NULL,
                    PRIMARY KEY (room, username)
                );
                CREATE TABLE IF NOT EXISTS deliveries (
                    seq         INTEGER NOT NULL,
                    username    TEXT NOT NULL,
                    received_ts INTEGER NOT NULL,
                    PRIMARY KEY (seq, username)
                );
                """
            )
            self._conn.commit()

    # ---------- users ----------

    def user_exists(self, username):
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM users WHERE username = ?", (username,)
            ).fetchone()
            return row is not None

    def create_user(self, username, password):
        """False if the name is already taken."""
        salt = os.urandom(16)
        pw_hash = _hash_password(password, salt)
        with self._lock:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO users (username, salt, pw_hash) VALUES (?, ?, ?)",
                (username, salt, pw_hash),
            )
            self._conn.commit()
            return cur.rowcount == 1

    def verify_user(self, username, password):
        with self._lock:
            row = self._conn.execute(
                "SELECT salt, pw_hash FROM users WHERE username = ?", (username,)
            ).fetchone()
        if row is None:
            return False
        return hmac.compare_digest(_hash_password(password, row["salt"]), row["pw_hash"])

    def check_user(self, username, password):
        return self.verify_user(username, password)

    # ---------- rooms ----------

    def room_exists(self, room):
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM rooms WHERE name = ?", (room,)
            ).fetchone()
            return row is not None

    def create_room(self, room):
        with self._lock:
            self._conn.execute("INSERT OR IGNORE INTO rooms (name) VALUES (?)", (room,))
            self._conn.commit()

    def add_member(self, room, username):
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO members (room, username) VALUES (?, ?)",
                (room, username),
            )
            self._conn.commit()

    def rooms_of(self, username):
        with self._lock:
            rows = self._conn.execute(
                "SELECT room FROM members WHERE username = ? ORDER BY room", (username,)
            ).fetchall()
            return [r["room"] for r in rows]

    def recipients_of(self, to):
        """All members for a #room, else just that user."""
        if to.startswith("#"):
            with self._lock:
                rows = self._conn.execute(
                    "SELECT username FROM members WHERE room = ?", (to,)
                ).fetchall()
                return [r["username"] for r in rows]
        return [to]

    # ---------- messages ----------

    def save_message(self, msg_id, sender, to, text, ts):
        """Returns (seq, is_new). A resend (same id) returns the old seq and is_new=False."""
        with self._lock:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO messages (id, sender, recipient, text, ts) "
                "VALUES (?, ?, ?, ?, ?)",
                (msg_id, sender, to, text, ts),
            )
            self._conn.commit()
            if cur.rowcount == 1:
                return cur.lastrowid, True
            row = self._conn.execute(
                "SELECT seq FROM messages WHERE id = ?", (msg_id,)
            ).fetchone()
            return row["seq"], False

    def fetch_after(self, username, last_seq):
        """The user's messages (sent, received, or to their rooms) after last_seq, oldest first."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT seq, id, sender, recipient, text, ts
                FROM messages
                WHERE seq > ?
                  AND (sender = ? OR recipient = ?
                       OR recipient IN (SELECT room FROM members WHERE username = ?))
                ORDER BY seq
                """,
                (last_seq, username, username, username),
            ).fetchall()
        return [
            {"seq": r["seq"], "id": r["id"], "from": r["sender"],
             "to": r["recipient"], "text": r["text"], "ts": r["ts"]}
            for r in rows
        ]

    def record_delivery(self, seq, username, received_ts):
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO deliveries (seq, username, received_ts) VALUES (?, ?, ?)",
                (seq, username, received_ts),
            )
            self._conn.commit()

    def mark_delivered(self, username, seq):
        self.record_delivery(seq, username, int(time.time() * 1000))

    def close(self):
        with self._lock:
            self._conn.close()
