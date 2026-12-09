"""Live counters behind /api/stats (keys: docs/PROTOCOL.md section 7). Owner: M4."""
import threading
import time
from collections import deque

from server import config

RELAY_SAMPLES = 200


class Stats:
    def __init__(self):
        self.lock = threading.Lock()   # called from every connection thread
        self.started_at = time.time()

        self.active = {"json": 0, "text": 0}
        self.bytes_total = {"json": {"in": 0, "out": 0}, "text": {"in": 0, "out": 0}}
        self.messages_total = 0

        # Rates use only the last STATS_WINDOW_SECONDS, so they move live.
        self.message_events = deque()   # timestamps
        self.in_events = deque()        # (timestamp, bytes)
        self.out_events = deque()       # (timestamp, bytes)
        self.relay_samples = deque(maxlen=RELAY_SAMPLES)

    # ---------- helpers (caller holds self.lock) ----------

    def _ensure(self, protocol):
        if protocol not in self.active:
            self.active[protocol] = 0
            self.bytes_total[protocol] = {"in": 0, "out": 0}

    def _prune(self, now):
        cutoff = now - config.STATS_WINDOW_SECONDS
        while self.message_events and self.message_events[0] < cutoff:
            self.message_events.popleft()
        while self.in_events and self.in_events[0][0] < cutoff:
            self.in_events.popleft()
        while self.out_events and self.out_events[0][0] < cutoff:
            self.out_events.popleft()

    # ---------- record_* ----------

    def connection_opened(self, protocol):
        with self.lock:
            self._ensure(protocol)
            self.active[protocol] += 1

    def connection_closed(self, protocol):
        with self.lock:
            self._ensure(protocol)
            self.active[protocol] = max(0, self.active[protocol] - 1)

    def record_in(self, protocol, nbytes):
        now = time.time()
        with self.lock:
            self._ensure(protocol)
            self.bytes_total[protocol]["in"] += nbytes
            self.in_events.append((now, nbytes))
            self._prune(now)

    def record_out(self, protocol, nbytes):
        now = time.time()
        with self.lock:
            self._ensure(protocol)
            self.bytes_total[protocol]["out"] += nbytes
            self.out_events.append((now, nbytes))
            self._prune(now)

    def record_message(self):
        now = time.time()
        with self.lock:
            self.messages_total += 1
            self.message_events.append(now)
            self._prune(now)

    def record_relay(self, ms):
        with self.lock:
            self.relay_samples.append(ms)

    # ---------- snapshot ----------

    def snapshot(self):
        now = time.time()
        with self.lock:
            self._prune(now)

            # Right after startup the window is not full yet.
            span = max(1.0, min(config.STATS_WINDOW_SECONDS, now - self.started_at))

            bytes_in = sum(n for _, n in self.in_events)
            bytes_out = sum(n for _, n in self.out_events)
            samples = list(self.relay_samples)

            return {
                "uptime_s": round(now - self.started_at),
                "active_connections": sum(self.active.values()),
                "connections_by_protocol": dict(self.active),
                "messages_total": self.messages_total,
                "messages_per_s": round(len(self.message_events) / span, 2),
                "bytes_in_per_s": round(bytes_in / span, 1),
                "bytes_out_per_s": round(bytes_out / span, 1),
                "bytes_by_protocol": {p: dict(b) for p, b in self.bytes_total.items()},
                "avg_relay_ms": round(sum(samples) / len(samples), 2) if samples else None,
                "_window_s": config.STATS_WINDOW_SECONDS,
            }
