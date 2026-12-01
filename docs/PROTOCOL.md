# Protocol contract

This file is the agreement between the server and the client, and between the
four of us. If your code follows this file, it will work with everyone else's.
**Changing anything here needs the whole team's agreement**, and the change must
be made in three places together: this file, `server/core/frame.py` and
`client/static/js/frame.js`.

## 1. Endpoints

| Endpoint | What it is |
|---|---|
| `GET /` | The chat web app (open it on the phone) |
| `GET /stats` | Live server dashboard (open it on the laptop) |
| `GET /api/stats` | The numbers behind the dashboard, as JSON (section 7) |
| `WS /ws?proto=json` | Chat socket using the JSON protocol |
| `WS /ws?proto=text` | Chat socket using our custom text protocol |

Transport is WebSocket over TCP, port 5000. One WebSocket message carries
exactly one frame. A client chooses its protocol when it connects; a JSON client
and a text client can chat with each other.

## 2. Frames

A frame is a **type** plus named **fields**. Both protocols carry exactly the
same frames; they only write them differently.

| Type | Direction | Fields | Meaning |
|---|---|---|---|
| `REGISTER` | client → server | `user`, `password` | Create an account. Success = `WELCOME` (you are logged in). |
| `HELLO` | client → server | `user`, `password`, `last_seq` | Log in. Sent again after **every** reconnect. |
| `WELCOME` | server → client | `user`, `rooms` | Login worked. `rooms` = rooms you are a member of. |
| `SEND` | client → server | `id`, `to`, `text`, `ts` | Send a message to a user or a room. |
| `ACK` | server → client | `id`, `seq` | Your `SEND` with this `id` is stored and got number `seq`. |
| `DELIVER` | server → client | `seq`, `id`, `from`, `to`, `text`, `ts` | A stored message to show. |
| `RECEIVED` | client → server | `seq` | I got and displayed the `DELIVER` with this `seq`. |
| `JOIN` | client → server | `room` | Join a room (created if new). Reply = a fresh `WELCOME`. |
| `PRESENCE` | server → client | `users` | Everyone online right now. |
| `ERROR` | server → client | `code`, `text` | Something failed. Codes are listed in `ErrorCode` in `frame.py`. |

### Field types and rules

- `seq`, `last_seq`, `ts` are **integers**. `ts` is milliseconds since 1970 (`Date.now()`).
- `rooms`, `users` are **lists of strings**. Every other field is a **string**.
- `id` is a random unique ID made by the **sender** before the first send
  (`newId()` in `frame.js`). A resend of the same message reuses the same `id`.
- `seq` is made by the **server** only (the database row number). It grows
  by one for every new message and is never reused.
- Usernames: 1-24 characters from `A-Z a-z 0-9 _ -`.
- Room names: `#` followed by the same characters, e.g. `#general`.
  So `to` starting with `#` means a room, anything else means a user.
- `text` is at most 2000 characters.
- A decoder must reject unknown types, missing fields and wrongly typed fields
  (`validate()` in `frame.py` does this check). Extra fields are ignored.

## 3. Protocol A: JSON (`proto=json`)

One flat JSON object per WebSocket message. `type` plus the fields, nothing nested.
Integers are JSON numbers, lists are JSON arrays.

```json
{"type":"SEND","id":"9b1c0e7a4f2d4c61","to":"bob","text":"hi bob","ts":1764547200000}
{"type":"ACK","id":"9b1c0e7a4f2d4c61","seq":42}
{"type":"PRESENCE","users":["alice","bob"]}
```

## 4. Protocol B: custom text protocol (`proto=text`)

Designed by us. A header line, a newline, then an optional body:

```
<TYPE> <key>=<value> <key>=<value> ...\n<body>
```

Rules:

1. The header line is the type, then `key=value` pairs separated by single spaces,
   ending with one `\n`. The `\n` is **always** there, even with no body.
2. Every value is **percent-encoded** (UTF-8, like a URL), so values never contain
   a space, `=` or newline. Keep `A-Z a-z 0-9 - _ . ~` as they are and encode
   everything else (`#` becomes `%23`). Python: `urllib.parse.quote(v, safe="-_.~")`.
   JavaScript: `encodeURIComponent(v)` and then also encode `! ' ( ) *`.
   Decoders must accept any valid `%XX`.
3. Integers are written in decimal. Lists are their percent-encoded items joined
   with `,` (an empty list is an empty value: `users=`).
4. The `text` field is **not** in the header. It is the **body**, written raw
   (not encoded) after the `\n`. When there is a body, the header must contain
   `len=<number of UTF-8 bytes in the body>`. `len` is reserved for this.
5. The decoder checks that the body really has `len` bytes. If it doesn't, the
   frame was cut or corrupted, so it is rejected with `ProtocolError`.
6. Encoders write fields in the order of the table in section 2, then `len`.

Examples (the `\n` is a real newline):

```
SEND id=9b1c0e7a4f2d4c61 to=bob ts=1764547200000 len=6\nhi bob
SEND id=0d2e5c8a1b7f4e39 to=%23general ts=1764547200000 len=9\nhello all
ACK id=9b1c0e7a4f2d4c61 seq=42\n
PRESENCE users=alice,bob\n
ERROR code=AUTH_FAILED len=14\nwrong password
```

Why it is designed this way (useful in the report and the oral defense):

- The header is cheap to read, and only the free text uses the length-prefixed body.
- `len` lets the receiver find where a frame ends and check that it is complete.
  WebSocket already keeps message boundaries, so here `len` acts as an integrity
  check, but it would also let the same protocol run over a raw TCP stream.
- Percent-encoding is what makes the header safe for any username, room or password.
- It is smaller than JSON for the same frame (no quotes, braces or repeated `"text":`),
  which is what we measure in the protocol comparison.

## 5. Conversations step by step

**Log in (also every reconnect)**
1. Client → `HELLO {user, password, last_seq}`. `last_seq` = biggest `seq` it has ever shown (0 on a new device).
2. Server checks the password. Wrong → `ERROR AUTH_FAILED` and close.
3. Server → `WELCOME {user, rooms}`.
4. Server → one `DELIVER` for every stored message with `seq > last_seq` that involves
   this user (sent by them, sent to them, or sent to one of their rooms), oldest first.
   This is the "instant sync after being offline".
5. Server → `PRESENCE` to everyone, because someone came online.

**Register**: `REGISTER {user, password}` → `WELCOME`, or `ERROR USER_EXISTS` / `BAD_NAME`.

**Send a message**
1. Client puts the `SEND` in its **outbox** (saved in `localStorage`) and sends it.
2. Server saves it. The database ignores an `id` it already has, so a resend is
   never stored twice.
3. Server → `ACK {id, seq}` to the sender. The client removes the message from the outbox.
4. If the message is new, the server sends `DELIVER` to **every open connection** of
   every person involved: the recipient (or every member of the room) **and** the sender.
   Sending it to the sender too keeps the sender's other devices in sync.
5. Each receiving client → `RECEIVED {seq}`.

The server holds the hub lock from "save" until "all DELIVERs sent", so every client
gets messages in increasing `seq` order. That is what makes `last_seq` safe to use.

**Join a room**: `JOIN {room}` → server creates the room if needed, adds you, replies
with a fresh `WELCOME` (the new room list).

**Disconnect**: the server forgets that connection. If the user has no other open
connection, everyone gets a new `PRESENCE`. Other clients are not affected.

## 6. Why no message is lost or duplicated

| Problem | What prevents it |
|---|---|
| Connection drops before the server got my message | It stays in the outbox until `ACK`; it is resent after reconnecting. |
| Server got it, but the `ACK` was lost | The resend has the same `id`; the database ignores it and the server just re-ACKs. |
| I was offline while others wrote to me | `HELLO` carries `last_seq`; the server sends everything newer. |
| The same message arrives twice (resend, or my own message coming back as `DELIVER`) | The client shows each `id` once; a second copy only updates the existing line. |
| Server restarts | Everything is in SQLite (`messages.db`), nothing lives only in memory. |

## 7. `/api/stats` response

Shared contract between the metrics code (member 4) and the dashboard page (member 3).

```json
{
  "uptime_s": 120,
  "active_connections": 4,
  "connections_by_protocol": {"json": 3, "text": 1},
  "online_users": ["alice", "bob", "carol", "dave"],
  "messages_total": 57,
  "messages_per_s": 0.8,
  "bytes_in_per_s": 410.5,
  "bytes_out_per_s": 1290.0,
  "bytes_by_protocol": {"json": {"in": 9000, "out": 21000}, "text": {"in": 3100, "out": 7400}},
  "avg_relay_ms": 12.4
}
```

`*_per_s` values are averages over the last few seconds. `avg_relay_ms` is the average
time from the server sending a `DELIVER` until the `RECEIVED` for it comes back
(both measured on the server's clock, so no clock sync between phones is needed).
