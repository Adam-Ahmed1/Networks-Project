"""Live server statistics for the /stats dashboard. Owner: member 4.

Other modules only call the record_* methods. The dashboard reads snapshot()
through GET /api/stats. The exact snapshot keys are a contract with the
dashboard page (member 3), listed in docs/PROTOCOL.md section 7.

All methods are called from many connection threads at once, so every
counter update must happen under self.lock.

Why a sliding window for the rates: an average since startup hides what is
happening right now. Only events from the last config.STATS_WINDOW_SECONDS
seconds are kept, so the rates rise and fall live during the demo.
"""
import threading
import time
from collections import deque

from server import config

RELAY_SAMPLES = 200  # avg_relay_ms uses only the most recent samples


class Stats:
    def __init__(self):
        self.lock = threading.Lock()
        self.started_at = time.time()

        # Open connections right now, per protocol.
        self.active = {"json": 0, "text": 0}
        # Lifetime bytes per protocol, for bytes_by_protocol.
        self.bytes_total = {"json": {"in": 0, "out": 0}, "text": {"in": 0, "out": 0}}
        # Chat messages stored since startup (new messages only, not resends).
        self.messages_total = 0

        # Recent events for the rates, oldest first.
        self.message_events = deque()   # timestamps
        self.in_events = deque()        # (timestamp, bytes)
        self.out_events = deque()       # (timestamp, bytes)
        # Recent DELIVER -> RECEIVED times in ms, measured on the server clock.
        self.relay_samples = deque(maxlen=RELAY_SAMPLES)

    # ------------------------------------------------------------- helpers

    def _ensure(self, protocol):
        """Create the counters for a protocol name we have not seen yet.
        Caller must hold self.lock."""
        if protocol not in self.active:
            self.active[protocol] = 0
            self.bytes_total[protocol] = {"in": 0, "out": 0}

    def _prune(self, now):
        """Drop events older than the window. Caller must hold self.lock.

        Also called on every record, not only in snapshot(), so the deques
        cannot grow without limit when nobody has the dashboard open.
        """
        cutoff = now - config.STATS_WINDOW_SECONDS
        while self.message_events and self.message_events[0] < cutoff:
            self.message_events.popleft()
        while self.in_events and self.in_events[0][0] < cutoff:
            self.in_events.popleft()
        while self.out_events and self.out_events[0][0] < cutoff:
            self.out_events.popleft()

    # ------------------------------------------------------ record_* methods

    def connection_opened(self, protocol):
        with self.lock:
            self._ensure(protocol)
            self.active[protocol] += 1

    def connection_closed(self, protocol):
        with self.lock:
            self._ensure(protocol)
            # max() stops a double close from making the count negative.
            self.active[protocol] = max(0, self.active[protocol] - 1)

    def record_in(self, protocol, nbytes):
        """One frame received from a client (bytes as received)."""
        now = time.time()
        with self.lock:
            self._ensure(protocol)
            self.bytes_total[protocol]["in"] += nbytes
            self.in_events.append((now, nbytes))
            self._prune(now)

    def record_out(self, protocol, nbytes):
        """One frame sent to a client."""
        now = time.time()
        with self.lock:
            self._ensure(protocol)
            self.bytes_total[protocol]["out"] += nbytes
            self.out_events.append((now, nbytes))
            self._prune(now)

    def record_message(self):
        """One new chat message was stored."""
        now = time.time()
        with self.lock:
            self.messages_total += 1
            self.message_events.append(now)
            self._prune(now)

    def record_relay(self, ms):
        """One DELIVER -> RECEIVED round trip, in milliseconds."""
        with self.lock:
            self.relay_samples.append(ms)

    # -------------------------------------------------------------- snapshot

    def snapshot(self):
        """Everything the dashboard shows, in the shape from docs/PROTOCOL.md section 7.

        The app adds "online_users" from the hub.
        """
        now = time.time()
        with self.lock:
            self._prune(now)

            # Right after startup the window is not full yet, so divide by
            # the real elapsed time (at least 1 s to avoid dividing by ~0).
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