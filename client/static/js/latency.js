// Latency test page (/latency): times SEND->ACK and SEND->DELIVER on one phone clock. Owner: M1.
// Plain WebSocket, no outbox, so a lost message counts as lost instead of being resent.

import { FrameType, newId, nowMs } from "./frame.js";
import { getProtocol } from "./protocols/index.js";

const TIMEOUT_MS = 5000;   // no reply after this = lost
const GAP_MS = 200;
const WARMUP = 2;          // not recorded
const TEXT_LENGTH = 32;

const $ = (id) => document.getElementById(id);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
let results = [];

class TestSocket {
  static open(protocol) {
    const scheme = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${scheme}//${location.host}/ws?proto=${protocol.name}`);
    return new Promise((resolve, reject) => {
      ws.onopen = () => resolve(new TestSocket(ws, protocol));
      ws.onerror = () => reject(new Error("could not connect to the server"));
    });
  }

  constructor(ws, protocol) {
    this.ws = ws;
    this.protocol = protocol;
    this.waiters = [];
    ws.onmessage = (event) => {
      const at = performance.now();   // clock first, before any other work
      const frame = this.protocol.decode(event.data);
      if (frame.type === FrameType.DELIVER) {
        this.send({ type: FrameType.RECEIVED, seq: frame.seq });
      }
      for (const waiter of [...this.waiters]) {
        if (waiter.match(frame)) waiter.done({ frame, at });
      }
    };
  }

  send(frame) {
    this.ws.send(this.protocol.encode(frame));
  }

  // Resolves with {frame, at}, or null after `ms`.
  wait(match, ms = TIMEOUT_MS) {
    return new Promise((resolve) => {
      const waiter = {
        match,
        done: (value) => {
          clearTimeout(timer);
          this.waiters = this.waiters.filter((w) => w !== waiter);
          resolve(value);
        },
      };
      const timer = setTimeout(() => waiter.done(null), ms);
      this.waiters.push(waiter);
    });
  }

  close() {
    this.ws.close();
  }
}

async function login(sock, user, password) {
  const isReply = (f) => f.type === FrameType.WELCOME || f.type === FrameType.ERROR;
  let reply = sock.wait(isReply);
  sock.send({ type: FrameType.REGISTER, user, password });
  let answer = await reply;
  if (answer?.frame.type === FrameType.ERROR && answer.frame.code === "USER_EXISTS") {
    reply = sock.wait(isReply);
    // Huge last_seq: skip the account's old history.
    sock.send({ type: FrameType.HELLO, user, password, last_seq: Number.MAX_SAFE_INTEGER });
    answer = await reply;
  }
  if (!answer) throw new Error("the server did not answer the login");
  if (answer.frame.type === FrameType.ERROR) {
    throw new Error(`${answer.frame.code}: ${answer.frame.text}`);
  }
}

async function timeOne(sock, user, text) {
  const id = newId();
  // Waiters set up before sending, so a fast reply is not missed.
  const ack = sock.wait((f) => f.type === FrameType.ACK && f.id === id);
  const deliver = sock.wait((f) => f.type === FrameType.DELIVER && f.id === id);
  const sentAt = performance.now();
  sock.send({ type: FrameType.SEND, id, to: user, text, ts: nowMs() });
  const [a, d] = await Promise.all([ack, deliver]);
  return {
    ack_ms: a ? round(a.at - sentAt) : null,
    deliver_ms: d ? round(d.at - sentAt) : null,
  };
}

async function runProtocol(protocolName, settings) {
  const protocol = getProtocol(protocolName);
  log(`${protocol.name}: connecting...`);
  const sock = await TestSocket.open(protocol);
  try {
    await login(sock, settings.user, settings.password);
    const samples = [];
    for (let i = -WARMUP + 1; i <= settings.count; i++) {
      const text = `latency ${protocol.name} ${i}/${settings.count} `.padEnd(TEXT_LENGTH, "x");
      const sample = await timeOne(sock, settings.user, text);
      if (i >= 1) {
        samples.push({ i, ...sample });
        log(`${protocol.name}: ${i}/${settings.count}  ack ${show(sample.ack_ms)}  deliver ${show(sample.deliver_ms)}`, true);
      }
      await sleep(GAP_MS);
    }
    const sendBytes = new TextEncoder().encode(protocol.encode({
      type: FrameType.SEND, id: newId(), to: settings.user, text: "x".repeat(TEXT_LENGTH), ts: nowMs(),
    })).length;
    return { protocol: protocol.name, samples, sendBytes };
  } finally {
    sock.close();
  }
}

// ---------- statistics ----------

const round = (ms) => Math.round(ms * 10) / 10;
const show = (ms) => (ms === null ? "LOST" : `${ms} ms`);

function summarize(values) {
  const ok = values.filter((v) => v !== null).sort((a, b) => a - b);
  if (!ok.length) return null;
  // Nearest-rank p95 and median rule match tools/latency_summary.py.
  const pick = (q) => ok[Math.min(ok.length - 1, Math.ceil(q * ok.length) - 1)];
  const mid = Math.floor(ok.length / 2);
  return {
    n: ok.length,
    lost: values.length - ok.length,
    avg: round(ok.reduce((s, v) => s + v, 0) / ok.length),
    median: ok.length % 2 ? ok[mid] : round((ok[mid - 1] + ok[mid]) / 2),
    p95: pick(0.95),
    min: ok[0],
    max: ok[ok.length - 1],
  };
}

// ---------- page ----------

function log(line, replaceLast = false) {
  const box = $("log");
  if (replaceLast && box.lastChild?.dataset.progress) box.lastChild.remove();
  const row = document.createElement("div");
  row.textContent = line;
  if (replaceLast) row.dataset.progress = "1";
  box.append(row);
}

function renderSummary() {
  const body = $("summary-body");
  body.replaceChildren();
  for (const result of results) {
    for (const [what, key] of [["SEND→ACK", "ack_ms"], ["SEND→DELIVER", "deliver_ms"]]) {
      const s = summarize(result.samples.map((x) => x[key]));
      const cells = [result.protocol, what, `${result.sendBytes} B`,
        ...(s ? [s.n, s.lost, s.avg, s.median, s.p95, s.min, s.max] : ["0", result.samples.length, "", "", "", "", ""])];
      const tr = document.createElement("tr");
      for (const cell of cells) {
        const td = document.createElement("td");
        td.textContent = cell;
        tr.append(td);
      }
      body.append(tr);
    }
  }
  $("summary").hidden = !results.length;
}

function settingsFromForm() {
  const form = $("form");
  const value = (name) => form.elements.namedItem(name).value.trim();
  // No "_": it separates the parts of the file name.
  const device = value("device").replace(/[^A-Za-z0-9-]/g, "") || "phone";
  return {
    device,
    label: value("label").replace(/[^A-Za-z0-9-]/g, "") || "run",
    user: `lat_${device}`.slice(0, 24),
    password: "latency-test",
    count: Math.max(10, Math.min(200, Number(value("count")) || 30)),
    protocols: value("protocols") === "both" ? ["json", "text"] : [value("protocols")],
  };
}

$("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const settings = settingsFromForm();
  $("run").disabled = $("save").disabled = true;
  $("log").replaceChildren();
  results = [];
  renderSummary();
  try {
    for (const name of settings.protocols) {
      results.push(await runProtocol(name, settings));
      renderSummary();
    }
    log(`done: ${settings.count} messages per protocol, user ${settings.user}`);
    $("save").disabled = false;
  } catch (error) {
    log(`error: ${error.message}`);
  } finally {
    $("run").disabled = false;
  }
});

$("save").addEventListener("click", async () => {
  const settings = settingsFromForm();
  for (const result of results) {
    const response = await fetch("/api/latency", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        label: settings.label, device: settings.device,
        protocol: result.protocol, samples: result.samples,
      }),
    });
    const answer = await response.json();
    log(response.ok ? `saved ${answer.saved}` : `not saved: ${answer.error}`);
  }
});
