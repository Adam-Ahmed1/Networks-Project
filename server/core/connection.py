"""One connected client (one browser tab on one phone). Owner: member 1 (transport).

Wraps the WebSocket together with the protocol this client chose and, after
login, the username. The hub only ever calls conn.send(frame); it never needs
to know how the frame is written on the wire.
"""
import itertools
import threading

from server.core.frame import Frame, FrameType

_next_id = itertools.count(1)


class Connection:
    def __init__(self, ws, protocol, stats):
        self.ws = ws
        self.protocol = protocol
        self.stats = stats
        self.id = next(_next_id)      # only for log messages
        self.user = None              # set by the hub after HELLO / REGISTER succeeds
        # Every connection runs in its own thread, but the hub may send to this
        # connection from another client's thread. Two threads writing to the
        # same socket at once could mix their bytes, so sending takes a lock.
        self._send_lock = threading.Lock()

    def send(self, frame: Frame):
        """Encode the frame with this client's protocol and send it.

        Raises the WebSocket's ConnectionClosed if the client is gone; the hub
        catches that so one dead client does not break delivery to the others.
        """
        raw = self.protocol.encode(frame)
        with self._send_lock:
            self.ws.send(raw)
        self.stats.record_out(self.protocol.name, len(raw.encode("utf-8")))

    def send_error(self, code, text):
        self.send(Frame(FrameType.ERROR, {"code": code, "text": text}))

    def close(self):
        """Close the socket from the server side (e.g. after a wrong password).

        This client's receive loop in app.py then ends, and its `finally`
        calls hub.detach() as for any other disconnect.
        """
        try:
            self.ws.close()
        except Exception:
            pass  # already closed: nothing left to do

    def __repr__(self):
        return f"<Connection #{self.id} user={self.user} proto={self.protocol.name}>"
