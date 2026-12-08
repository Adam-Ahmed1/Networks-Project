"""All server settings in one place. Change values here, not inside other modules.

Each value can be overridden with an environment variable, e.g. on PowerShell:
    $env:CHAT_PORT = "8000"; python -m server.app
"""
import os

# 0.0.0.0 = listen on every network interface of the laptop (Wi-Fi included).
# With 127.0.0.1 only the laptop itself could connect, not the phones.
HOST = os.environ.get("CHAT_HOST", "0.0.0.0")
PORT = int(os.environ.get("CHAT_PORT", "5000"))

# SQLite file, created on first run. Not committed to git (see .gitignore).
DB_PATH = os.environ.get("CHAT_DB", "messages.db")

# Protocol used when a client connects to /ws without ?proto=...
DEFAULT_PROTOCOL = "json"

# The server pings every client this often (WebSocket ping/pong). A phone that
# goes into airplane mode never sends a TCP close, so without pings the server
# would count it as connected for minutes. With pings, a client that misses one
# pong is closed after 3-6 s, and the dashboard's connection count drops.
PING_INTERVAL_SECONDS = int(os.environ.get("CHAT_PING_INTERVAL", "3"))

# Rates on the dashboard (messages/s, bytes/s) are averaged over this many seconds.
STATS_WINDOW_SECONDS = 5
