"""The hub: the protocol-independent heart of the server.

It knows who is online, stores messages through the database and routes them
to the right connections. It only sees Frame objects, never raw text, so it
works the same for JSON clients and text-protocol clients.

Owners: member 1 (routing, sync, presence) and member 4 (register, rooms).
The full message flows are in docs/PROTOCOL.md section 5 - read that first.

Threading: every client connection runs in its own thread, and all of them
call into this one Hub object. Anything that touches self.online, or that
must happen in order (save + deliver), runs while holding self.lock.
"""
import logging
import threading
import time

from server.core.frame import ErrorCode, Frame, FrameType, ROOM_RE, is_valid_username  # noqa: F401  (Frame used once implemented)

log = logging.getLogger(__name__)


class Hub:
    def __init__(self, db, stats):
        self.db = db
        self.stats = stats
        # RLock (not Lock) so a method holding the lock can call another one that takes it too.
        self.lock = threading.RLock()
        # username -> set of open Connections. One user can be online from
        # several devices/tabs at once, which is why it is a set.
        self.online = {}
        self._deliver_sent = {}
        self._handlers = {
            FrameType.REGISTER: self._on_register,
            FrameType.HELLO: self._on_hello,
            FrameType.SEND: self._on_send,
            FrameType.RECEIVED: self._on_received,
            FrameType.JOIN: self._on_join,
        }

    # ---------- called by server/app.py ----------

    def attach(self, conn):
        """A socket opened. The client is not logged in yet."""
        self.stats.connection_opened(conn.protocol.name)
        log.info("%r opened", conn)

    def detach(self, conn):
        """A socket closed (cleanly or not). Must never disturb other clients."""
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
        """Route one decoded frame from `conn` to the right handler."""
        handler = self._handlers.get(frame.type)
        if handler is None:
            # e.g. a client sending ACK or DELIVER, which only the server may send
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
        """REGISTER {user, password}: create the account, log in, send WELCOME.

        Why no self.lock here: db.create_user is already atomic (the username is
        a PRIMARY KEY, so two people registering the same name at the same moment
        cannot both succeed). _login and _broadcast_presence take the hub lock
        themselves where they need it.
        """
        if conn.user is not None:
            # handle() lets REGISTER through before login; a logged-in socket must not re-register.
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

        # A new account has no rooms and no history yet.
        self._login(conn, user)
        self._send_welcome(conn, [])
        self._broadcast_presence()

    def _on_hello(self, conn, frame):
        # TODO(M1) (password check uses member 4's db.check_user):
        #   1. db.check_user(user, password) False -> ERROR AUTH_FAILED, then close.
        #   2. self._login(conn, user)
        #   3. send WELCOME {user, rooms: <rooms the user is in, db method by M4>}
        #   4. for each row in db.fetch_after(user, frame["last_seq"]):
        #          conn.send(DELIVER frame built from the row)   <- offline sync
        #   5. self._broadcast_presence()
        raise NotImplementedError("TODO(M1): Hub._on_hello")

    def _on_send(self, conn, frame):
        # TODO(M1):
        #   Hold self.lock for steps 2-4 so every client sees seqs in order.
        #   1. `to` must be an existing user or room -> else ERROR UNKNOWN_RECIPIENT.
        #   2. seq, is_new = db.save_message(id, conn.user, to, text, ts)
        #   3. conn.send(ACK {id, seq})           <- always, even for a resend
        #   4. if is_new: build DELIVER and send it to every person in
        #      db.recipients_of(to) plus conn.user, using self._send_to_user().
        #      If not new, do NOT deliver again (that would be a duplicate).
        #   5. self.stats.record_message()
        raise NotImplementedError("TODO(M1): Hub._on_send")

    def _on_received(self, conn, frame):
        # TODO(M1): db.mark_delivered(conn.user, frame["seq"]).
        # TODO(M4): if a DELIVER send time was remembered for (seq, user),
        #   call self.stats.record_relay(ms) for the avg_relay_ms metric.
        raise NotImplementedError("TODO(M1): Hub._on_received")

    def _on_join(self, conn, frame):
        """JOIN {room}: create the room if new, add the user, reply with a fresh WELCOME.

        handle() has already checked that the user is logged in, so conn.user is set.
        """
        room = frame["room"]
        if not ROOM_RE.fullmatch(room):
            conn.send_error(ErrorCode.BAD_NAME, "invalid room name")
            return

        # Both calls are INSERT OR IGNORE in the database, so joining twice is harmless.
        self.db.create_room(room)
        self.db.add_member(room, conn.user)

        # The new room list tells the phone to show the room as a conversation.
        self._send_welcome(conn, self.db.rooms_of(conn.user))

    # ---------- helpers ----------

    def _login(self, conn, username):
        """Mark `conn` as belonging to `username` and list it as online."""
        conn.user = username
        with self.lock:
            self.online.setdefault(username, set()).add(conn)

    def _send_to_user(self, username, frame):
        """Send `frame` to every open connection of `username` (all their devices).

        An offline user gets nothing here, and that is not a loss: the message is
        already in the database, and HELLO's last_seq sync sends it on reconnect.
        """
        # Copy the set while holding the lock: another client's thread may log a
        # device in or out while we loop, and a set must not change mid-loop.
        with self.lock:
            conns = list(self.online.get(username, ()))

        for conn in conns:
            if frame.type == FrameType.DELIVER:
                # Noted before sending, so a fast RECEIVED can never arrive first.
                self._note_deliver_sent(frame["seq"], username)
            try:
                conn.send(frame)
            except Exception as error:
                # This socket is closing (tab closed, Wi-Fi gone). Catch everything,
                # not only ConnectionClosed, because one dead client must never stop
                # delivery to the others. Its own thread calls detach() to clean up.
                log.info("could not send %s to %r: %s", frame.type, conn, error)

    def _broadcast_presence(self):
        """Tell every online device who is online now. Called when someone comes or goes."""
        users = self.online_users()   # one snapshot, so every device gets the same list
        frame = Frame(FrameType.PRESENCE, {"users": users})
        for username in users:
            self._send_to_user(username, frame)

    def _send_welcome(self, conn, rooms):
        """Send WELCOME {user, rooms} to this connection."""
        conn.send(Frame(FrameType.WELCOME, {"user": conn.user, "rooms": rooms}))


    def _note_deliver_sent(self, seq, username):
        """Remember when a DELIVER went out. M1 calls this from _send_to_user."""
        with self.lock:
            if len(self._deliver_sent) > 5000:
                # Offline users never answer; clear so the dict cannot grow forever.
                self._deliver_sent.clear()
            self._deliver_sent[(seq, username)] = time.monotonic()

    def _note_received(self, seq, username):
        """A RECEIVED came back: report the round trip. M1 calls this from _on_received."""
        with self.lock:
            sent = self._deliver_sent.pop((seq, username), None)
        if sent is not None:
            self.stats.record_relay((time.monotonic() - sent) * 1000)