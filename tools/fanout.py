"""Group fan-out vs one-to-one delivery time: the additional-feature comparison
for the report (group chat). Reuses BenchClient from tools/bench.py.

Usage, from the repository root, with the server running:
    python -m tools.fanout --server 127.0.0.1:5000

For each N it connects one sender and N receivers. All of them live in this
one process, so every time is read from one clock:
  one-to-one  the sender writes to ONE receiver while all N are online
  group       the sender writes to a room whose members are all N receivers
Each message's time is measured from SEND until the first and until the last
receiver has its DELIVER. The server delivers to room members one after the
other, so "last" should grow with N for groups and stay flat for one-to-one.
The result is saved as docs/results/fanout.csv.
"""
import argparse
import statistics
import threading
import time
import uuid
from pathlib import Path

from server.core.frame import FrameType
from server.protocols import PROTOCOLS
from tools.bench import TIMEOUT_S, BenchClient, p95, report

TEXT = "fan-out test message, 32 chars."   # same size as the /latency page


def join(client, room):
    """JOIN a room and wait for the WELCOME that confirms it."""
    client.welcomed.clear()
    client.send(FrameType.JOIN, room=room)
    if not client.welcomed.wait(TIMEOUT_S):
        raise RuntimeError(f"{client.user} could not join {room}: {client.error}")


def measure(server, protocol, n, count, mode):
    run_id = uuid.uuid4().hex[:8]
    sender = BenchClient(server, protocol, f"f{run_id}_s")
    receivers = []
    try:
        sender.register()
        for i in range(n):
            receivers.append(BenchClient(server, protocol, f"f{run_id}_{i}"))
            receivers[-1].register()
            receivers[-1].sender = sender.user      # count only this sender's messages
        if mode == "group":
            room = f"#g{run_id}"
            for client in [sender, *receivers]:
                join(client, room)
            to, targets = room, receivers
        else:
            to, targets = receivers[0].user, receivers[:1]

        sent_at = {}
        for _ in range(count):
            msg_id = uuid.uuid4().hex
            sender.acked[msg_id] = threading.Event()   # BenchClient expects one per ACK
            sent_at[msg_id] = time.perf_counter()
            sender.send(FrameType.SEND, id=msg_id, to=to, text=TEXT, ts=int(time.time() * 1000))
            # Wait until every target has it (the arrival times themselves are
            # stamped by each reader thread, so this polling does not affect them).
            deadline = time.monotonic() + TIMEOUT_S
            while time.monotonic() < deadline and not all(
                any(k == msg_id for k, _ in r.deliveries) for r in targets
            ):
                time.sleep(0.001)
            time.sleep(0.05)                          # one message at a time

        first, last, lost, duplicated = [], [], 0, 0
        for msg_id, start in sent_at.items():
            arrivals = []
            for r in targets:
                times = [t for k, t in r.deliveries if k == msg_id]
                lost += not times
                duplicated += max(0, len(times) - 1)
                arrivals += times[:1]
            if arrivals:
                first.append((min(arrivals) - start) * 1000)
                last.append((max(arrivals) - start) * 1000)
        return {
            "mode": mode,
            "protocol": protocol.name,
            "receivers": n,
            "messages": count,
            "first_ms_avg": round(statistics.mean(first), 2),
            "last_ms_avg": round(statistics.mean(last), 2),
            "last_ms_p95": round(p95(last), 2),
            "lost": lost,
            "duplicated": duplicated,
        }
    finally:
        for client in [sender, *receivers]:
            client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--server", default="127.0.0.1:5000")
    parser.add_argument("--receivers", type=int, nargs="+", default=[1, 2, 4, 8, 16])
    parser.add_argument("--messages", type=int, default=30, help="messages per measurement")
    parser.add_argument("--protocol", choices=list(PROTOCOLS), default="json")
    parser.add_argument("--out", type=Path, default=Path("docs/results"))
    args = parser.parse_args()
    protocol = PROTOCOLS[args.protocol]
    rows = [
        measure(args.server, protocol, n, args.messages, mode)
        for n in args.receivers
        for mode in ("one-to-one", "group")
    ]
    report(rows, args.out / "fanout.csv")


if __name__ == "__main__":
    main()
