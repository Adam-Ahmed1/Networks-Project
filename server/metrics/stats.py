"""Live server statistics for the /stats dashboard. Owner: member 4.

Other modules only call the record_* methods. The dashboard reads snapshot()
through GET /api/stats. The exact snapshot keys are a contract with the
dashboard page (member 3), listed in docs/PROTOCOL.md section 7.

All methods are called from many connection threads at once, so every
counter update must happen under self.lock.
"""
import threading
import time

from server import config


class Stats:
    def __init__(self):
        self.lock = threading.Lock()
        self.started_at = time.time()
        # TODO(M4): add the counters you need, for example:
        #   active connections per protocol, total messages, bytes in/out per
        #   protocol, and a deque of (timestamp, bytes) events for the rates.

    def connection_opened(self, protocol):
        pass  # TODO(M4): +1 active connection for this protocol

    def connection_closed(self, protocol):
        pass  # TODO(M4): -1 active connection for this protocol

    def record_in(self, protocol, nbytes):
        pass  # TODO(M4): count bytes received (for bytes_in_per_s and bytes_by_protocol)

    def record_out(self, protocol, nbytes):
        pass  # TODO(M4): count bytes sent

    def record_message(self):
        pass  # TODO(M4): +1 chat message stored (for messages_total and messages_per_s)

    def record_relay(self, ms):
        pass  # TODO(M4): one DELIVER -> RECEIVED time, for avg_relay_ms

    def snapshot(self):
        """Everything the dashboard shows, in the shape from docs/PROTOCOL.md section 7.

        The app adds "online_users" from the hub.
        """
        # TODO(M4): fill in real values. Rates = events in the last
        # config.STATS_WINDOW_SECONDS seconds divided by that window.
        return {
            "uptime_s": round(time.time() - self.started_at),
            "active_connections": 0,
            "connections_by_protocol": {"json": 0, "text": 0},
            "messages_total": 0,
            "messages_per_s": 0.0,
            "bytes_in_per_s": 0.0,
            "bytes_out_per_s": 0.0,
            "bytes_by_protocol": {"json": {"in": 0, "out": 0}, "text": {"in": 0, "out": 0}},
            "avg_relay_ms": None,
            "_window_s": config.STATS_WINDOW_SECONDS,
        }
