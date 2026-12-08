"""Benchmark for the report's performance section. Owner: member 2.

Usage, from the repository root:
    python -m tools.bench --sizes-only                      # no server needed
    python -m tools.bench --server 192.168.1.10:5000        # full run

It measures, for each protocol:
  * frame size in bytes (WebSocket payload, without the few WebSocket header bytes)
  * SEND -> ACK round trip, and SEND -> DELIVER at the recipient
  * messages/second as the number of clients N grows
  * lost and duplicated messages

All fake clients live in this one process, so every time is read from one clock.
The results are CSV files in docs/results/.

Each client waits for the ACK before sending its next message, so throughput is
"what N busy users get", not the server's absolute maximum. Every run creates new
accounts: start the server with CHAT_DB=bench.db to keep the real database clean.
"""
import argparse
import csv
import statistics
import threading
import time
import uuid
from pathlib import Path

from simple_websocket import Client, ConnectionClosed   # installed with flask-sock

from server.core.frame import Frame, FrameType
from server.protocols import PROTOCOLS

TIMEOUT_S = 10


def sample_frames():
    """Typical frames for the size comparison."""
    msg_id = "0" * 32
    ts = 1764547200000
    message = {"id": msg_id, "to": "bob", "ts": ts}
    return {
        "HELLO": Frame(FrameType.HELLO, {"user": "alice", "password": "secret123", "last_seq": 42}),
        "SEND short": Frame(FrameType.SEND, {**message, "text": "hi bob"}),
        "SEND Arabic": Frame(FrameType.SEND, {**message, "text": "مرحبا، كيف حالك؟"}),
        "SEND 500 chars": Frame(FrameType.SEND, {**message, "text": "a" * 500}),
        "DELIVER": Frame(FrameType.DELIVER, {**message, "seq": 42, "from": "alice", "text": "hi bob"}),
        "ACK": Frame(FrameType.ACK, {"id": msg_id, "seq": 42}),
        "RECEIVED": Frame(FrameType.RECEIVED, {"seq": 42}),
        "PRESENCE": Frame(FrameType.PRESENCE, {"users": ["alice", "bob", "carol", "dave"]}),
    }


def size_rows():
    return [
        {"frame": label, **{name: len(p.encode(frame).encode("utf-8")) for name, p in PROTOCOLS.items()}}
        for label, frame in sample_frames().items()
    ]


class BenchClient:
    """One fake phone. A reader thread handles incoming frames while run() sends."""

    def __init__(self, server, protocol, user):
        self.protocol = protocol
        self.user = user
        self.ws = Client(f"ws://{server}/ws?proto={protocol.name}")
        self.send_lock = threading.Lock()      # sender and reader share the socket
        self.welcomed = threading.Event()
        self.acked = {}                        # message id -> Event
        self.ack_times = {}                    # message id -> arrival time
        self.deliveries = []                   # (message id, arrival time) from our peer
        self.sender = None                     # whose messages we expect
        self.error = None
        threading.Thread(target=self._read, daemon=True).start()

    def send(self, frame_type, **fields):
        with self.send_lock:
            self.ws.send(self.protocol.encode(Frame(frame_type, fields)))

    def _read(self):
        try:
            while True:
                frame = self.protocol.decode(self.ws.receive())
                now = time.perf_counter()
                if frame.type == FrameType.WELCOME:
                    self.welcomed.set()
                elif frame.type == FrameType.ACK:
                    self.ack_times[frame["id"]] = now
                    self.acked[frame["id"]].set()
                elif frame.type == FrameType.DELIVER:
                    # Our own messages also come back; count only the peer's.
                    if frame["from"] == self.sender:
                        self.deliveries.append((frame["id"], now))
                    self.send(FrameType.RECEIVED, seq=frame["seq"])
                elif frame.type == FrameType.ERROR:
                    self.error = f"{frame['code']}: {frame['text']}"
        except ConnectionClosed:
            pass
        except Exception as error:             # shown by the main thread
            self.error = repr(error)

    def register(self):
        self.send(FrameType.REGISTER, user=self.user, password="bench")
        if not self.welcomed.wait(TIMEOUT_S):
            raise RuntimeError(f"no WELCOME for {self.user}: {self.error or 'check the server log'}")

    def run(self, to, count, text, sent_at, start):
        start.wait()
        try:
            for _ in range(count):
                msg_id = uuid.uuid4().hex
                done = self.acked[msg_id] = threading.Event()
                sent_at[msg_id] = time.perf_counter()
                self.send(FrameType.SEND, id=msg_id, to=to, text=text, ts=int(time.time() * 1000))
                if not done.wait(TIMEOUT_S):
                    self.error = self.error or "timed out waiting for ACK"
                    return
        except ConnectionClosed:
            self.error = self.error or "server closed the connection"

    def close(self):
        try:
            self.ws.close()
        except ConnectionClosed:
            pass


def p95(values):
    return sorted(values)[max(0, round(0.95 * len(values)) - 1)]


def run_once(server, protocol, n, count, text):
    """N clients in a ring (client i writes to client i+1), `count` messages each."""
    run_id = uuid.uuid4().hex[:8]
    clients = []
    try:
        for i in range(n):
            clients.append(BenchClient(server, protocol, f"b{run_id}_{i}"))
            clients[-1].register()
        for i, client in enumerate(clients):
            client.sender = clients[i - 1].user

        sent_at = {}
        start = threading.Barrier(n + 1)       # everyone starts at the same moment
        threads = [
            threading.Thread(target=c.run, args=(clients[(i + 1) % n].user, count, text, sent_at, start))
            for i, c in enumerate(clients)
        ]
        for thread in threads:
            thread.start()
        start.wait()
        began = time.perf_counter()
        for thread in threads:
            thread.join()

        # The last DELIVERs may still be on the way.
        deadline = time.monotonic() + TIMEOUT_S
        while any(len(c.deliveries) < count for c in clients) and time.monotonic() < deadline:
            time.sleep(0.05)
        time.sleep(0.2)                        # let late duplicates show up
        errors = [c.error for c in clients if c.error]
        if errors:
            raise RuntimeError(errors[0])

        ack_times = {k: v for c in clients for k, v in c.ack_times.items()}
        rtt = [(ack_times[k] - sent_at[k]) * 1000 for k in ack_times]
        delivered = [(k, t) for c in clients for k, t in c.deliveries]
        delay = [(t - sent_at[k]) * 1000 for k, t in delivered]
        unique = len({k for k, _ in delivered})
        return {
            "protocol": protocol.name,
            "clients": n,
            "messages": n * count,
            "ack_ms_avg": round(statistics.mean(rtt), 2),
            "ack_ms_p95": round(p95(rtt), 2),
            "deliver_ms_avg": round(statistics.mean(delay), 2) if delay else "",
            "messages_per_s": round(len(rtt) / (max(ack_times.values()) - began), 1),
            "lost": n * count - unique,
            "duplicated": len(delivered) - unique,
        }
    finally:
        for client in clients:
            client.close()


def report(rows, path):
    """Print the rows as a table and save them as CSV."""
    columns = list(rows[0])
    widths = [max(len(c), *(len(str(r[c])) for r in rows)) for c in columns]
    for line in [columns] + [[r[c] for c in columns] for r in rows]:
        print("  ".join(str(v).ljust(w) for v, w in zip(line, widths)))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    print(f"saved {path}\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--server", default="127.0.0.1:5000")
    parser.add_argument("--clients", type=int, nargs="+", default=[1, 2, 4, 8, 16])
    parser.add_argument("--messages", type=int, default=200, help="messages per client")
    parser.add_argument("--label", default="run", help="file name tag, e.g. near or far")
    parser.add_argument("--out", type=Path, default=Path("docs/results"))
    parser.add_argument("--sizes-only", action="store_true")
    args = parser.parse_args()
    if args.messages < 1 or min(args.clients) < 1:
        parser.error("--messages and --clients must be at least 1")

    report(size_rows(), args.out / "frame_sizes.csv")
    if args.sizes_only:
        return
    rows = [
        run_once(args.server, protocol, n, args.messages, "hello from the benchmark")
        for protocol in PROTOCOLS.values()
        for n in args.clients
    ]
    report(rows, args.out / f"load_{args.label}.csv")


if __name__ == "__main__":
    main()
