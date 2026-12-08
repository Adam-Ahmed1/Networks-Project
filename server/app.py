"""Server entry point: web pages, the stats API and the chat WebSocket.

Run from the repository root (not from inside server/):
    python -m server.app

This file only wires the pieces together:
    socket text --(protocol.decode)--> Frame --> hub.handle()
    hub --> conn.send(Frame) --(protocol.encode)--> socket text
The real logic lives in core/, protocols/, storage/ and metrics/.
"""
import csv
import logging
import re
import socket
from pathlib import Path

from flask import Flask, jsonify, render_template, request
from flask_sock import Sock
from simple_websocket import ConnectionClosed

from server import config
from server.core.connection import Connection
from server.core.frame import ErrorCode
from server.core.hub import Hub
from server.metrics.stats import Stats
from server.protocols import ProtocolError, get_protocol
from server.storage.db import Database

log = logging.getLogger("server")

CLIENT_DIR = Path(__file__).resolve().parent.parent / "client"
RESULTS_DIR = Path(__file__).resolve().parent.parent / "docs" / "results"

app = Flask(
    __name__,
    template_folder=str(CLIENT_DIR / "templates"),
    static_folder=str(CLIENT_DIR / "static"),
)
# Keepalive: detect phones that vanished without closing the socket (see config.py).
app.config["SOCK_SERVER_OPTIONS"] = {"ping_interval": config.PING_INTERVAL_SECONDS}
sock = Sock(app)

stats = Stats()
db = Database(config.DB_PATH)
hub = Hub(db, stats)


@app.get("/")
def chat_page():
    return render_template("index.html")


@app.get("/stats")
def stats_page():
    return render_template("stats.html")


@app.get("/api/stats")
def stats_api():
    data = stats.snapshot()
    data["online_users"] = hub.online_users()
    return jsonify(data)


@app.get("/latency")
def latency_page():
    """Latency test for the report, run on a phone (see static/js/latency.js)."""
    return render_template("latency.html")


@app.post("/api/latency")
def save_latency():
    """Save one /latency run as docs/results/latency_<label>_<device>_<protocol>.csv.

    The phone measures and the laptop keeps the file, so the numbers end up in
    the repository for the report without copying anything off the phone.
    """
    data = request.get_json(silent=True) or {}
    samples = data.get("samples")
    if not isinstance(samples, list) or not 1 <= len(samples) <= 1000:
        return jsonify(error="samples must be a list of 1-1000 entries"), 400

    rows = []
    for sample in samples:
        if not isinstance(sample, dict):
            return jsonify(error="each sample must be an object"), 400
        row = {"i": sample.get("i")}
        for key in ("ack_ms", "deliver_ms"):
            value = sample.get(key)
            if value is not None and not isinstance(value, (int, float)):
                return jsonify(error=f"{key} must be a number or null"), 400
            row[key] = "" if value is None else value   # empty cell = lost
        rows.append(row)

    # Only letters, digits and - from the phone reach the file name, so a label
    # can never point the file outside docs/results. "_" is kept out because it
    # separates the three parts (tools/latency_summary.py splits on it).
    parts = [re.sub(r"[^A-Za-z0-9-]", "", str(data.get(key, "")))[:24] or "x"
             for key in ("label", "device", "protocol")]
    path = RESULTS_DIR / f"latency_{'_'.join(parts)}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=["i", "ack_ms", "deliver_ms"])
        writer.writeheader()
        writer.writerows(rows)
    log.info("saved %s (%d samples)", path.name, len(rows))
    return jsonify(saved=f"docs/results/{path.name}")


@sock.route("/ws")
def chat_socket(ws):
    """Runs once per client, in that client's own thread, until it disconnects."""
    protocol = get_protocol(request.args.get("proto", config.DEFAULT_PROTOCOL))
    if protocol is None:
        ws.close(reason=1008, message="unknown protocol")
        return

    conn = Connection(ws, protocol, stats)
    hub.attach(conn)
    try:
        while True:
            raw = ws.receive()   # blocks until the next WebSocket message arrives
            if not isinstance(raw, str):
                conn.send_error(ErrorCode.BAD_FRAME, "only text messages are allowed")
                continue
            stats.record_in(protocol.name, len(raw.encode("utf-8")))
            try:
                frame = protocol.decode(raw)
            except ProtocolError as error:
                # A malformed frame is the client's mistake: tell it, keep the connection.
                conn.send_error(ErrorCode.BAD_FRAME, str(error))
                continue
            hub.handle(conn, frame)
    except ConnectionClosed:
        pass  # normal: the tab was closed, the phone locked, or Wi-Fi dropped
    except Exception:
        # A bug while serving this client closes only this client's socket.
        # Every other client runs in its own thread and is not affected.
        log.exception("error while serving %r", conn)
    finally:
        hub.detach(conn)


def lan_ip():
    """The laptop's IP address on the local network (what phones should type).

    Connecting a UDP socket sends no packet; it only makes the OS choose the
    network interface it would use to reach the internet, and we read its IP.
    """
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("8.8.8.8", 80))
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    print(f"Chat:      http://{lan_ip()}:{config.PORT}/")
    print(f"Dashboard: http://{lan_ip()}:{config.PORT}/stats")
    # threaded=True: each client connection gets its own thread, so many phones
    # can be connected at the same time.
    app.run(host=config.HOST, port=config.PORT, threaded=True)
