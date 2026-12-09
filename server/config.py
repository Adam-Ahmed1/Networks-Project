"""Server settings. Each can be overridden with an environment variable. Shared."""
import os

HOST = os.environ.get("CHAT_HOST", "0.0.0.0")   # every interface, so phones can reach it
PORT = int(os.environ.get("CHAT_PORT", "5000"))

DB_PATH = os.environ.get("CHAT_DB", "messages.db")

DEFAULT_PROTOCOL = "json"

# Airplane mode sends no TCP close; a missed pong drops the client within 3-6 s.
PING_INTERVAL_SECONDS = int(os.environ.get("CHAT_PING_INTERVAL", "3"))

STATS_WINDOW_SECONDS = 5
