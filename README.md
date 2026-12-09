# Networks-Project

Real-time client-server messaging system for CSEN 503 (Winter 2026).
One laptop runs the server; each team member's phone opens the chat in its
browser over the same Wi-Fi.

> **Status: skeleton.** The structure, the shared contract and the wiring are in
> place. The logic is marked `TODO(M1)` ... `TODO(M4)` for the owner of each part.
> Read [`docs/PROTOCOL.md`](docs/PROTOCOL.md) before writing any code.

## Interface

Works on phones and laptops. One log per conversation (a user or a `#room`), an online
strip, All / People / Rooms tabs, profile and settings (theme, list layout), and a live
`/stats` dashboard.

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

On the laptop, open `http://localhost:5000/` (not the Wi-Fi address) to see the
"Server status" button on the login page. Phones use the Wi-Fi address and do not see it.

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
| `client/templates/`, `client/static/css/`, `client/static/img/` | Chat page, dashboard page, styles and logo | M3 |
| `client/static/js/frame.js` | Same contract as `frame.py`, for the browser | team |
| `client/static/js/protocols/` | JSON and text protocol in JavaScript | M2 |
| `client/static/js/connection.js` | Reconnect, outbox, `last_seq` | M1 |
| `client/static/js/ui.js`, `stats.js` | Everything on screen | M3 |
| `client/static/js/app.js` | Client wiring | shared (M1) |
| `tests/` | Contract and protocol tests | M2 (+ everyone) |
| `tools/bench.py` | Performance measurements for the report | M2 |
| `tools/ui_demo.py` | Try the interface with fake data, no server needed | M3 |
| `docs/PROTOCOL.md` | The shared contract | team |

M1 = transport & reliability, M2 = protocols, M3 = user interface, M4 = storage, features & metrics.

## Team rules

- Work on your own branch (`m1-transport`, `m2-protocols`, `m3-ui`, `m4-storage`)
  and merge into `main` through a pull request that one other member reviews.
- Commit small and often, with clear messages, from your own GitHub account.
- Contract files (`docs/PROTOCOL.md`, `frame.py`, `frame.js`) change only after the
  team agrees, and all three change in the same commit.
- Before your part is "done": comments explain *why*, the tests pass, and you can
  explain every line, because each of us is questioned on the whole design.
