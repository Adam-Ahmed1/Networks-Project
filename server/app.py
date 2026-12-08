"""Server entry point: web pages, the stats API and the chat WebSocket.

Run from the repository root (not from inside server/):
    python -m server.app

This file only wires the pieces together:
    socket text --(protocol.decode)--> Frame --> hub.handle()
    hub --> conn.send(Frame) --(protocol.encode)--> socket text
The real logic lives in core/, protocols/, storage/ and metrics/.
"""
import logging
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
