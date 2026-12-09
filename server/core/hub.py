"""Routes frames between connections and the database (protocol-independent).

Owners: M1 (login, send, sync, presence), M4 (register, rooms, relay timing).
"""
import logging
import threading
import time

from server.core.frame import ErrorCode, Frame, FrameType, ROOM_RE, is_valid_username

log = logging.getLogger(__name__)


class Hub:
    def __init__(self, db, stats):
        self.db = db
        self.stats = stats
        self.lock = threading.RLock()   # re-entrant: locked methods call each other
        self.online = {}                # username -> set of open Connections (one per device)
        self._deliver_sent = {}
        self._handlers = {
            FrameType.REGISTER: self._on_register,
            FrameType.HELLO: self._on_hello,
            FrameType.SEND: self._on_send,
            FrameType.RECEIVED: self._on_received,
            FrameType.JOIN: self._on_join,
        }

    # ---------- called by server/app.py (M1) ----------

    def attach(self, conn):
        self.stats.connection_opened(conn.protocol.name)
        log.info("%r opened", conn)

    def detach(self, conn):
        self.stats.connection_closed(conn.protocol.name)
        log.info("%r closed", conn)
        if conn.user is None:
            return
        with self.lock:
            conns = self.online.get(conn.user, set())
            conns.discard(conn)
            went_offline = not conns
            if went_offline:
                self.online.pop(conn.user, None)
        if went_offline:
            self._broadcast_presence()

    def handle(self, conn, frame):
        handler = self._handlers.get(frame.type)
        if handler is None:
            conn.send_error(ErrorCode.BAD_FRAME, f"clients cannot send {frame.type}")
            return
        if conn.user is None and frame.type not in (FrameType.REGISTER, FrameType.HELLO):
            conn.send_error(ErrorCode.NOT_LOGGED_IN, "send HELLO or REGISTER first")
            return
        handler(conn, frame)

    def online_users(self):
        with self.lock:
            return sorted(self.online)

    # ---------- frame handlers ----------

    def _on_register(self, conn, frame):
        """M4. No hub lock needed: the username is a PRIMARY KEY, so create_user is atomic."""
        if conn.user is not None:
            conn.send_error(ErrorCode.BAD_FRAME, "already logged in")
            return

        user = frame["user"]
        password = frame["password"]

        if not is_valid_username(user):
            conn.send_error(ErrorCode.BAD_NAME, "invalid username")
            return
        if not password:
            conn.send_error(ErrorCode.BAD_FRAME, "password required")
            return
        if not self.db.create_user(user, password):
            conn.send_error(ErrorCode.USER_EXISTS, "username already taken")
            return

        self._login(conn, user)
        self._send_welcome(conn, [])
        self._broadcast_presence()

    def _on_hello(self, conn, frame):
        """M1. Log in, then send everything after last_seq (offline sync)."""
        if conn.user is not None:
            conn.send_error(ErrorCode.BAD_FRAME, "already logged in")
            return

        user = frame["user"]
        if not self.db.check_user(user, frame["password"]):
            conn.send_error(ErrorCode.AUTH_FAILED, "wrong username or password")
            conn.close()
            return

        # Same lock as _on_send: a message is either synced here or delivered live, never both.
        with self.lock:
            self._login(conn, user)
            self._send_welcome(conn, self.db.rooms_of(user))
            for row in self.db.fetch_after(user, frame["last_seq"]):
                conn.send(Frame(FrameType.DELIVER, row))
        self._broadcast_presence()

    def _on_send(self, conn, frame):
        """M1. Store, ACK, and deliver only if new (a resend reuses the id)."""
        to = frame["to"]
        known = self.db.room_exists(to) if ROOM_RE.fullmatch(to) else self.db.user_exists(to)
        if not known:
            conn.send_error(ErrorCode.UNKNOWN_RECIPIENT, f"no user or room called {to}")
            return

        # Held from save to the last DELIVER, so every device sees seqs in order.
        with self.lock:
            seq, is_new = self.db.save_message(
                frame["id"], conn.user, to, frame["text"], frame["ts"]
            )
            try:
                conn.send(Frame(FrameType.ACK, {"id": frame["id"], "seq": seq}))
            except Exception as error:
                log.info("could not ACK %r: %s", conn, error)

            if is_new:
                deliver = Frame(FrameType.DELIVER, {
                    "seq": seq, "id": frame["id"], "from": conn.user,
                    "to": to, "text": frame["text"], "ts": frame["ts"],
                })
                # Sender included so their other devices stay in sync.
                for username in set(self.db.recipients_of(to)) | {conn.user}:
                    self._send_to_user(username, deliver)

        if is_new:
            self.stats.record_message()

    def _on_received(self, conn, frame):
        """M1."""
        self.db.mark_delivered(conn.user, frame["seq"])
        self._note_received(frame["seq"], conn.user)

    def _on_join(self, conn, frame):
        """M4. Create the room if new, add the user, reply with a fresh WELCOME."""
        room = frame["room"]
        if not ROOM_RE.fullmatch(room):
            conn.send_error(ErrorCode.BAD_NAME, "invalid room name")
            return

        self.db.create_room(room)
        self.db.add_member(room, conn.user)
        self._send_welcome(conn, self.db.rooms_of(conn.user))

    # ---------- helpers ----------

    def _login(self, conn, username):
        conn.user = username
        with self.lock:
            self.online.setdefault(username, set()).add(conn)

    def _send_to_user(self, username, frame):
        """M1. Send to every open device of `username`; offline users catch up on HELLO."""
        with self.lock:
            conns = list(self.online.get(username, ()))

        for conn in conns:
            if frame.type == FrameType.DELIVER:
                self._note_deliver_sent(frame["seq"], username)
            try:
                conn.send(frame)
            except Exception as error:
                # One dead socket must never stop delivery to the others.
                log.info("could not send %s to %r: %s", frame.type, conn, error)

    def _broadcast_presence(self):
        users = self.online_users()
        frame = Frame(FrameType.PRESENCE, {"users": users})
        for username in users:
            self._send_to_user(username, frame)

    def _send_welcome(self, conn, rooms):
        conn.send(Frame(FrameType.WELCOME, {"user": conn.user, "rooms": rooms}))

    # ---------- relay-time metric (M4) ----------

    def _note_deliver_sent(self, seq, username):
        with self.lock:
            if len(self._deliver_sent) > 5000:
                self._deliver_sent.clear()   # offline users never answer
            self._deliver_sent[(seq, username)] = time.monotonic()

    def _note_received(self, seq, username):
        with self.lock:
            sent = self._deliver_sent.pop((seq, username), None)
        if sent is not None:
            self.stats.record_relay((time.monotonic() - sent) * 1000)
