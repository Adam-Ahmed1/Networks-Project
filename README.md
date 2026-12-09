# Er8y - a real-time client-server chat

CSEN 503 (Winter 2026). One laptop runs the server; the phones open the chat in
their browsers over the same Wi-Fi or hotspot. No app to install.

What it does:

- **Accounts:** register and log in (passwords stored as salted PBKDF2 hashes).
- **One-to-one and group chat:** write to a user or to a `#room`; joining a room creates it.
- **Two application-layer protocols:** JSON and a custom text protocol, picked at login.
  Clients on different protocols chat with each other.
- **Reliability:** every message is ACKed; unACKed messages wait in an outbox and are
  resent after a reconnect; the sender-made id stops duplicates; messages sent while a
  phone was offline arrive on its next login (`last_seq` sync).
- **Presence:** who is online, updated live; dead connections are dropped within 3-6 s.
- **Live metrics:** `/stats` dashboard (connections, msg/s, bytes/s, relay time) and a
  `/latency` test page for phones.

Design and results: [`docs/Design-Document.pdf`](docs/Design-Document.pdf).
Frame contract: [`docs/PROTOCOL.md`](docs/PROTOCOL.md).

## Run it

From the repository root, in PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m server.app
```

The server prints the address to open on the phones, e.g. `http://192.168.1.10:5000/`,
and the dashboard address `/stats`. The phones must be on the same Wi-Fi as the laptop,
and Windows Firewall must allow Python on **private** networks (Windows asks the first time).

Tests: `python -m unittest discover tests`

## How it fits together

```
phone browser                          laptop (Flask + flask-sock)
---------------                        ----------------------------------------------
ui.js  <->  app.js  <->  connection.js  ==WebSocket==>  app.py  ->  protocols/  ->  Frame
                          protocols/*.js  (json | text)               |
                                                                  core/hub.py  ->  storage/db.py (SQLite)
                                                                      |
                                                                  metrics/stats.py  ->  /stats page
```

Every protocol turns text on the socket into a **Frame** (type + fields) and back.
Everything behind the protocols only sees Frames, so JSON clients and text-protocol
clients can chat with each other.

## Layout and owners

| Path | What | Owner |
|---|---|---|
| `server/app.py` | Entry point: routes, WebSocket loop, LAN IP | shared (M1) |
| `server/config.py` | Host, port, database file, defaults | shared |
| `server/core/frame.py` | Frame types, fields, validation - **contract** | team |
| `server/core/connection.py` | One connected client, thread-safe send | M1 |
| `server/core/hub.py` | Login, routing, ACK, offline sync, presence, rooms | M1 + M4 |
| `server/protocols/` | `base.py` interface, `json_proto.py`, `text_proto.py` | M2 |
| `server/storage/db.py` | SQLite: users, messages, rooms, deliveries | M4 |
| `server/metrics/stats.py` | Live counters for `/api/stats` | M4 |
| `client/templates/`, `client/static/css/` | Chat page and dashboard page | M3 |
| `client/static/js/frame.js` | Same contract as `frame.py`, for the browser | team |
| `client/static/js/protocols/` | JSON and text protocol in JavaScript | M2 |
| `client/static/js/connection.js` | Reconnect, outbox, `last_seq` | M1 |
| `client/static/js/ui.js`, `stats.js` | Everything on screen | M3 |
| `client/static/js/app.js` | Client wiring | shared (M1) |
| `tests/` | Contract and protocol tests | M2 (+ everyone) |
| `tools/bench.py` | Protocol benchmark (sizes, load) | M2 |
| `client/templates/latency.html`, `client/static/js/latency.js`, `tools/latency_summary.py` | Phone latency test and summary | M1 |
| `tools/fanout.py` | Group fan-out vs one-to-one | M1 |
| `docs/PROTOCOL.md` | The shared contract | team |

| Member | Role |
|---|---|
| M1 Adam | Transport & reliability |
| M2 Abdalla | Protocols |
| M3 Ahmed | User interface |
| M4 Sherif | Storage, features & metrics |

## Team rules

- Work on your own branch (`m1-transport`, `m2-protocols`, `m3-ui`, `m4-storage`)
  and merge into `main` through a pull request that one other member reviews.
- Commit small and often, with clear messages, from your own GitHub account.
- Contract files (`docs/PROTOCOL.md`, `frame.py`, `frame.js`) change only after the
  team agrees, and all three change in the same commit.
- Before your part is "done": the tests pass and you can explain every line,
  because each of us is questioned on the whole design.
