"""Summarize the /latency runs for the report. Owner: member 1.

Usage, from the repository root, after saving runs from the phones:
    python -m tools.latency_summary

Reads every docs/results/latency_<label>_<device>_<protocol>.csv written by the
/latency page and prints one Markdown table (also saved as
docs/results/latency_summary.md) that can be pasted into the README.

Each row is one run: how many messages arrived, how many were lost, and the
average, median and 95th percentile of SEND -> ACK and SEND -> DELIVER in ms.
"""
import csv
import math
import statistics
from pathlib import Path

RESULTS = Path("docs/results")


def percentile(values, q):
    """Nearest-rank percentile: the value below which q of the samples fall."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * q) - 1)] if ordered else None


def describe(values):
    if not values:
        return ["-", "-", "-"]
    return [f"{statistics.mean(values):.1f}", f"{statistics.median(values):.1f}",
            f"{percentile(values, 0.95):.1f}"]


def summarize(path):
    """One table row for one CSV file."""
    label, device, protocol = path.stem.removeprefix("latency_").split("_", 2)
    with path.open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    ack = [float(r["ack_ms"]) for r in rows if r["ack_ms"]]
    deliver = [float(r["deliver_ms"]) for r in rows if r["deliver_ms"]]
    lost = sum(1 for r in rows if not r["ack_ms"] or not r["deliver_ms"])
    return [label, device, protocol, str(len(rows)), str(lost), *describe(ack), *describe(deliver)]


def main():
    files = sorted(RESULTS.glob("latency_*_*_*.csv"))
    if not files:
        print(f"no runs found in {RESULTS}/ - save one from the /latency page first")
        return
    header = ["run", "device", "protocol", "sent", "lost",
              "ACK avg", "ACK median", "ACK p95", "DELIVER avg", "DELIVER median", "DELIVER p95"]
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(summarize(path)) + " |" for path in files]
    table = "\n".join(lines)
    print(table)
    out = RESULTS / "latency_summary.md"
    out.write_text("All times in ms, measured on the phone with one clock.\n\n" + table + "\n", encoding="utf-8")
    print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
