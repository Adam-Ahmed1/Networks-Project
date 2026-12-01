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

# Rates on the dashboard (messages/s, bytes/s) are averaged over this many seconds.
STATS_WINDOW_SECONDS = 5
