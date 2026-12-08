// Live server dashboard. Owner: member 3 (page) - the numbers come from member 4.
// Polls GET /api/stats once a second and updates the cards in place (no page reload).
// The JSON keys are listed in docs/PROTOCOL.md section 7. A missing key shows "–",
// so the page keeps working while member 4 is still adding counters.

const $ = (id) => document.getElementById(id);
const PROTO_NAME = { json: "JSON", text: "Custom text" };
const SECONDS = 60;                       // length of the small charts
const history = { msgs: [], conns: [] };

const oneDecimal = new Intl.NumberFormat([], { maximumFractionDigits: 1 });
const whole = new Intl.NumberFormat([], { maximumFractionDigits: 0 });

/** 1536 -> ["1.5", "KB"] */
function size(n) {
  n = Number(n) || 0;
  if (n >= 1048576) return [oneDecimal.format(n / 1048576), "MB"];
  if (n >= 1024) return [oneDecimal.format(n / 1024), "KB"];
  return [whole.format(n), "B"];
}
const has = (v) => typeof v === "number" && Number.isFinite(v);
const num = (v, fmt = whole) => (has(v) ? fmt.format(v) : "–");

function uptime(seconds) {
  if (!has(seconds)) return ["–", ""];
  const h = Math.floor(seconds / 3600), m = Math.floor((seconds % 3600) / 60), s = Math.floor(seconds % 60);
  return [h ? `${h}h ${m}m` : m ? `${m}m ${s}s` : `${s}s`, `${whole.format(seconds)} seconds`];
}

function hue(name) {
  let h = 0;
  for (const ch of name) h = (h * 31 + ch.charCodeAt(0)) % 360;
  return h;
}

function chip(name) {
  const dot = document.createElement("span");
  dot.className = "av sm on";
  dot.style.cssText = `--h:${hue(name)}`;
  dot.textContent = name.slice(0, 2).toUpperCase();
  const label = document.createElement("span");
  label.textContent = name;
  const node = document.createElement("span");
  node.className = "chip";
  node.append(dot, label);
  return node;
}

/** Draw `values` (newest on the right) into an <svg> with an .area and a .line path. */
function spark(svg, values) {
  const max = Math.max(1, ...values) * 1.15;
  const step = 120 / (SECONDS - 1);
  const offset = SECONDS - values.length;
  const points = values.map((v, i) => `${((offset + i) * step).toFixed(1)} ${(39 - (v / max) * 36).toFixed(1)}`);
  if (!points.length) { svg.querySelector(".line").setAttribute("d", ""); svg.querySelector(".area").setAttribute("d", ""); return; }
  const line = `M${points.join(" L")}`;
  const first = ((offset) * step).toFixed(1);
  svg.querySelector(".line").setAttribute("d", line);
  svg.querySelector(".area").setAttribute("d", `${line} L120 40 L${first} 40 Z`);
}

function push(list, value) {
  list.push(has(value) ? value : 0);
  if (list.length > SECONDS) list.shift();
}

function render(stats) {
  const byProto = stats.connections_by_protocol ?? {};
  $("v-conns").textContent = num(stats.active_connections);
  $("n-conns").textContent = Object.keys(byProto).length
    ? Object.entries(byProto).map(([p, n]) => `${PROTO_NAME[p] ?? p}: ${n}`).join("   ")
    : "";
  $("v-msgs").textContent = num(stats.messages_per_s, oneDecimal);
  $("n-msgs").textContent = has(stats.messages_total) ? `${whole.format(stats.messages_total)} in total` : "";

  const [inValue, inUnit] = size(stats.bytes_in_per_s);
  const [outValue, outUnit] = size(stats.bytes_out_per_s);
  $("v-in").textContent = has(stats.bytes_in_per_s) ? inValue : "–";
  $("u-in").textContent = `${inUnit}/s`;
  $("v-out").textContent = has(stats.bytes_out_per_s) ? outValue : "–";
  $("u-out").textContent = `${outUnit}/s`;
  $("v-relay").textContent = num(stats.avg_relay_ms, oneDecimal);
  const [upValue, upNote] = uptime(stats.uptime_s);
  $("v-up").textContent = upValue;
  $("n-up").textContent = upNote;

  push(history.msgs, stats.messages_per_s);
  push(history.conns, stats.active_connections);
  spark($("spark-msgs"), history.msgs);
  spark($("spark-conns"), history.conns);

  const users = Array.isArray(stats.online_users) ? stats.online_users : [];
  $("users").replaceChildren(...(users.length ? users.map(chip) : [Object.assign(document.createElement("span"), { className: "note", textContent: "No one is online" })]));

  const bytes = stats.bytes_by_protocol ?? {};
  const names = [...new Set([...Object.keys(byProto), ...Object.keys(bytes)])];
  const total = names.reduce((sum, p) => sum + (bytes[p]?.in ?? 0) + (bytes[p]?.out ?? 0), 0);
  $("protocols").replaceChildren(...names.map((p) => {
    const traffic = bytes[p];
    const share = total && traffic ? ((traffic.in + traffic.out) / total) * 100 : 0;
    const cells = [PROTO_NAME[p] ?? p, num(byProto[p]), traffic ? size(traffic.in).join(" ") : "–", traffic ? size(traffic.out).join(" ") : "–"];
    const tr = document.createElement("tr");
    for (const text of cells) { const td = document.createElement("td"); td.textContent = text; tr.append(td); }
    const bar = document.createElement("td");
    bar.innerHTML = `<div class="share" title="${Math.round(share)}% of all bytes"><i style="width:${share}%"></i></div>`;
    tr.append(bar);
    return tr;
  }));
}

function setLive(ok) {
  const live = $("live");
  live.textContent = ok ? "Live" : "Server not reachable";
  live.classList.toggle("bad", !ok);
  $("dash").classList.toggle("stale", !ok);
}

async function refresh() {
  try {
    const response = await fetch("/api/stats", { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    render(await response.json());
    setLive(true);
    $("updated").textContent = `Updated ${new Date().toLocaleTimeString()}`;
  } catch (error) {
    setLive(false);
    $("updated").textContent = `Could not read /api/stats: ${error.message}`;
  }
}

refresh();
setInterval(refresh, 1000);
