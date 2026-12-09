"""One connected client: its WebSocket, protocol and username. Owner: M1."""
import itertools
import threading

from server.core.frame import Frame, FrameType

_next_id = itertools.count(1)


class Connection:
    def __init__(self, ws, protocol, stats):
        self.ws = ws
        self.protocol = protocol
        self.stats = stats
        self.id = next(_next_id)
        self.user = None
        # Other clients' threads also send here; the lock keeps frames from interleaving.
        self._send_lock = threading.Lock()

    def send(self, frame: Frame):
        raw = self.protocol.encode(frame)
        with self._send_lock:
            self.ws.send(raw)
        self.stats.record_out(self.protocol.name, len(raw.encode("utf-8")))

    def send_error(self, code, text):
        self.send(Frame(FrameType.ERROR, {"code": code, "text": text}))

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass

    def __repr__(self):
        return f"<Connection #{self.id} user={self.user} proto={self.protocol.name}>"
