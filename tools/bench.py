"""Benchmark for the report's performance section. Owner: member 2.

Plan (TODO(M2)):
  - Connect N fake clients to ws://<server>:5000/ws?proto=json (then proto=text),
    REGISTER/HELLO each, and send K messages between them.
  - Measure on the sending side, with one clock (no phone clock sync needed):
      * round-trip time SEND -> ACK  (latency)
      * bytes per frame for each protocol (size comparison)
      * messages/second the server handles as N grows (scalability: N = 1, 2, 4, 8, 16)
  - Print a table and save a CSV in docs/results/ for the report.

Needs a Python WebSocket client, e.g. `pip install websocket-client`
(add it to requirements.txt when you start). Reuse server/protocols to
encode/decode, so the benchmark speaks exactly the same protocols as the app.

Usage idea:
    python -m tools.bench --server 192.168.1.10:5000 --clients 4 --messages 200
"""


def main():
    raise NotImplementedError("TODO(M2): tools/bench.py")


if __name__ == "__main__":
    main()
