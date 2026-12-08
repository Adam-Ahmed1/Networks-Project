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

from server.core.frame import ErrorCode, Frame, FrameType, ROOM_RE, is_valid_username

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
        """HELLO {user, password, last_seq}: log in, then send what this device missed.

        The phone sends HELLO on its first connect and again after every
        reconnect, so this is also where offline sync happens.
        """
        if conn.user is not None:
            conn.send_error(ErrorCode.BAD_FRAME, "already logged in")
            return

        user = frame["user"]
        if not self.db.check_user(user, frame["password"]):
            # Same answer for "no such user" and "wrong password", so the error
            # does not tell a stranger which usernames exist.
            conn.send_error(ErrorCode.AUTH_FAILED, "wrong username or password")
            conn.close()
            return

        # Hold the lock from login until the last missed message is sent.
        # _on_send holds the same lock from save to deliver, so each message
        # lands in exactly one of two places: saved before this block -> sent
        # below by fetch_after; saved after -> delivered live, because this
        # connection is already online. Never both (duplicate), never neither (loss).
        with self.lock:
            self._login(conn, user)
            self._send_welcome(conn, self.db.rooms_of(user))
            # last_seq = biggest seq this device has shown (0 on a new device,
            # which makes this the full history).
            for row in self.db.fetch_after(user, frame["last_seq"]):
                conn.send(Frame(FrameType.DELIVER, row))
        self._broadcast_presence()

    def _on_send(self, conn, frame):
        """SEND {id, to, text, ts}: store the message, ACK it, deliver it once."""
        to = frame["to"]
        known = self.db.room_exists(to) if ROOM_RE.fullmatch(to) else self.db.user_exists(to)
        if not known:
            conn.send_error(ErrorCode.UNKNOWN_RECIPIENT, f"no user or room called {to}")
            return

        # One lock from save to the last DELIVER: two phones sending at the same
        # moment are handled one after the other, so every device receives seqs
        # in increasing order. That is what makes last_seq safe to sync from.
        with self.lock:
            # The id was made by the phone. A resend reuses it, and the database
            # then returns the existing seq with is_new=False.
            seq, is_new = self.db.save_message(
                frame["id"], conn.user, to, frame["text"], frame["ts"]
            )
            try:
                # ACK always, even for a resend: the ACK of the first try may be
                # the thing that got lost, and the phone resends until it gets one.
                conn.send(Frame(FrameType.ACK, {"id": frame["id"], "seq": seq}))
            except Exception as error:
                # The sender vanished after we stored the message. Still deliver
                # it to the others; the sender's outbox resends and is re-ACKed.
                log.info("could not ACK %r: %s", conn, error)

            if is_new:
                deliver = Frame(FrameType.DELIVER, {
                    "seq": seq, "id": frame["id"], "from": conn.user,
                    "to": to, "text": frame["text"], "ts": frame["ts"],
                })
                # The sender is included so their other devices see the message
                # too. A set, so a room member who is also the sender gets one copy.
                for username in set(self.db.recipients_of(to)) | {conn.user}:
                    self._send_to_user(username, deliver)
            # Not new = already delivered the first time. Delivering again
            # would be a duplicate, so a resend only gets its ACK.

        if is_new:
            self.stats.record_message()

    def _on_received(self, conn, frame):
        """RECEIVED {seq}: this device has shown the message."""
        self.db.mark_delivered(conn.user, frame["seq"])
        # Closes the DELIVER -> RECEIVED round trip for the avg_relay_ms metric.
        self._note_received(frame["seq"], conn.user)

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