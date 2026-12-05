"""SQLite storage layer for Networks Chat.

Owner: M4. Only core/hub.py calls this module; protocols and the UI never do.

Why one shared connection + one lock: every client has its own server thread,
and a sqlite3 connection is not safe to use from several threads at once.
check_same_thread=False lets threads share it, and the RLock makes sure only
one thread uses it at a time.

Why seq is AUTOINCREMENT: the contract says seq is made by the server only,
grows by one per new message and is never reused. AUTOINCREMENT guarantees
the number is not recycled even if rows are deleted.
"""

import hashlib
import hmac
import os
import sqlite3
import threading
import time

PBKDF2_ITERATIONS = 200_000


def _hash_password(password, salt):
    """Return the PBKDF2-HMAC-SHA256 hash of password with the given salt."""
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )


class Database:
    def __init__(self, path):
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

    # ------------------------------------------------------------------ users

    def user_exists(self, username):
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM users WHERE username = ?", (username,)
            ).fetchone()
            return row is not None

    def create_user(self, username, password):
        """Create an account. Returns False if the name is already taken."""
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
        """True only if the user exists and the password matches."""
        with self._lock:
            row = self._conn.execute(
                "SELECT salt, pw_hash FROM users WHERE username = ?", (username,)
            ).fetchone()
        if row is None:
            return False
        # compare_digest avoids leaking information through timing differences
        return hmac.compare_digest(_hash_password(password, row["salt"]), row["pw_hash"])

    def check_user(self, username, password):
        """Name used by hub._on_hello (M1). Same as verify_user."""
        return self.verify_user(username, password)

    # ------------------------------------------------------------------ rooms

    def room_exists(self, room):
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM rooms WHERE name = ?", (room,)
            ).fetchone()
            return row is not None

    def create_room(self, room):
        """Create the room if it does not exist yet (safe to call twice)."""
        with self._lock:
            self._conn.execute("INSERT OR IGNORE INTO rooms (name) VALUES (?)", (room,))
            self._conn.commit()

    def add_member(self, room, username):
        """Add the user to the room (adding twice does nothing)."""
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO members (room, username) VALUES (?, ?)",
                (room, username),
            )
            self._conn.commit()

    def rooms_of(self, username):
        """Sorted list of the rooms this user belongs to (sent in WELCOME)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT room FROM members WHERE username = ? ORDER BY room", (username,)
            ).fetchall()
            return [r["room"] for r in rows]

    def recipients_of(self, to):
        """Who should receive a message addressed to `to`.

        A room gives all its members; a username gives just that user.
        The hub adds the sender's own connections separately.
        """
        if to.startswith("#"):
            with self._lock:
                rows = self._conn.execute(
                    "SELECT username FROM members WHERE room = ?", (to,)
                ).fetchall()
                return [r["username"] for r in rows]
        return [to]

    # --------------------------------------------------------------- messages

    def save_message(self, msg_id, sender, to, text, ts):
        """Store a message. Returns (seq, is_new).

        A resend carries the same id: the UNIQUE column rejects it, so we look
        up the existing seq and return is_new=False. The hub then re-ACKs
        without delivering again, which is what prevents duplicates.
        """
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
        """Every message with seq > last_seq that this user sent, received,
        or that went to one of their rooms, oldest first.

        With last_seq=0 on a new device this returns the full history.
        """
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
        # Keys match the DELIVER frame fields (from/to), not the column names.
        return [
            {"seq": r["seq"], "id": r["id"], "from": r["sender"],
             "to": r["recipient"], "text": r["text"], "ts": r["ts"]}
            for r in rows
        ]

    def record_delivery(self, seq, username, received_ts):
        """Remember that `username` confirmed seq (RECEIVED frame)."""
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO deliveries (seq, username, received_ts) VALUES (?, ?, ?)",
                (seq, username, received_ts),
            )
            self._conn.commit()

    def mark_delivered(self, username, seq):
        """Name used by hub._on_received (M1). Argument order is (user, seq)."""
        self.record_delivery(seq, username, int(time.time() * 1000))

    def close(self):
        with self._lock:
            self._conn.close()