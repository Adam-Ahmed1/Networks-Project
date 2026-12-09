# Measurement setup (2026-12-09)

Server: Dell Latitude 5440 laptop, `python -m server.app` with `CHAT_DB=results.db`
(a separate, empty database), Flask dev server, port 5000.
Network: Wi-Fi hotspot of the Samsung S26; the laptop and all phones joined it.

| Device name | Phone |
|---|---|
| phoneA | iPhone 14 Pro Max |
| phoneB | Realme C25s |
| phoneC | Vivo V2430 |
| phoneD | Samsung S26 (also the hotspot) |

## Phone runs (`/latency` page, `latency_<run>_<device>_<protocol>.csv`)

Each run: 2 warm-up messages (not counted), then 30 timed messages per protocol,
32-character text, 200 ms gap, sent to the phone's own account, times from
`performance.now()` on the phone. An empty cell would mean no reply within 5 s.

| Run | Phones | Distance to hotspot |
|---|---|---|
| near | phoneA alone | about 1 m, same room |
| far | phoneA alone | about 10 m, 4-5 walls in between |
| busy | phoneA-D at the same time | all about 1 m |
| near2 | phoneA alone again (repeat of near, B and C off the hotspot) | about 1 m |

`stats_after_busy.png` is the `/stats` dashboard right after the busy run
(average relay time 79.2 ms, 384 messages in total).

## Laptop runs (clients on the laptop itself, 127.0.0.1)

- `fanout.csv`: `python -m tools.fanout` - group of N vs one-to-one, 30 messages, JSON.
- `load_laptop.csv`, `frame_sizes.csv`: `python -m tools.bench --label laptop` -
  N clients in a ring, 200 messages each, "hello from the benchmark".
- `load_laptop2.csv`, `load_laptop22.csv`, `load_laptop222.csv`: the same load test
  repeated 3 times later that night; the PDF reports their median. `load_laptop.csv`
  (the first run) was 2-4x faster, so it is kept as the best case.
- `latency_summary.md`: `python -m tools.latency_summary` over the phone CSVs.
