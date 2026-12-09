// Client transport: reconnect, outbox of unACKed SENDs, last_seq. Owner: M1.

import { FrameType } from "./frame.js";

const FIRST_RETRY_MS = 1000;
const MAX_RETRY_MS = 10000;

export class Connection {
  constructor(protocol, { user, onFrame, onStatus, makeHello }) {
    this.protocol = protocol;
    this.onFrame = onFrame;
    this.onStatus = onStatus;
    this.makeHello = makeHello;
    this.outboxKey = `outbox:${user}`;
    this.socket = null;
    this.ready = false;        // WELCOMEd on the current socket
    this.stopped = false;      // after stop(): never reconnect
    this.retryMs = FIRST_RETRY_MS;
    this.retryTimer = null;

    // Network back (airplane mode off): the old socket may look open but be dead.
    window.addEventListener("online", () => this.#reconnectNow(true));
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") this.#reconnectNow(false);
    });
  }

  connect() {
    if (this.stopped) return;
    clearTimeout(this.retryTimer);
    this.retryTimer = null;
    this.#dropSocket();

    const scheme = location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${scheme}//${location.host}/ws?proto=${this.protocol.name}`;
    this.onStatus("connecting");
    const socket = new WebSocket(url);
    this.socket = socket;

    // Each handler ignores events from a socket that was already replaced.
    socket.addEventListener("open", () => {
      if (socket !== this.socket) return;
      this.retryMs = FIRST_RETRY_MS;
      this.onStatus("online");
      this.#write(this.makeHello());
    });

    socket.addEventListener("message", (event) => {
      if (socket !== this.socket) return;
      let frame;
      try {
        frame = this.protocol.decode(event.data);
      } catch (error) {
        console.error("could not decode frame from server", error, event.data);
        return;
      }
      if (frame.type === FrameType.WELCOME && !this.ready) {
        // Resend only after login; WELCOME also answers JOIN, so once per socket.
        this.ready = true;
        this.#flushOutbox();
      }
      this.onFrame(frame);
    });

    socket.addEventListener("close", () => {
      if (socket !== this.socket) return;
      this.socket = null;
      this.ready = false;
      this.onStatus("offline");
      this.#scheduleReconnect();
    });
  }

  stop() {
    this.stopped = true;
    clearTimeout(this.retryTimer);
    this.retryTimer = null;
    this.#dropSocket();
  }

  send(frame) {
    if (frame.type === FrameType.SEND) {
      // Saved before sending, so a reload or a dead socket cannot lose it.
      const outbox = this.#readOutbox();
      if (!outbox.some((f) => f.id === frame.id)) outbox.push(frame);
      this.#writeOutbox(outbox);
    }
    if (this.ready && this.socket?.readyState === WebSocket.OPEN) {
      this.#write(frame);
    }
  }

  acknowledge(id) {
    this.#writeOutbox(this.#readOutbox().filter((f) => f.id !== id));
  }

  // ---------- private ----------

  #write(frame) {
    this.socket.send(this.protocol.encode(frame));
  }

  // Same ids, so anything the server already stored is only re-ACKed.
  #flushOutbox() {
    for (const frame of this.#readOutbox()) this.#write(frame);
  }

  #readOutbox() {
    try {
      return JSON.parse(localStorage.getItem(this.outboxKey)) ?? [];
    } catch {
      return [];
    }
  }

  #writeOutbox(frames) {
    localStorage.setItem(this.outboxKey, JSON.stringify(frames));
  }

  // Backoff 1, 2, 4, 8, then 10 s.
  #scheduleReconnect() {
    if (this.stopped || this.retryTimer) return;
    this.retryTimer = setTimeout(() => {
      this.retryTimer = null;
      this.connect();
    }, this.retryMs);
    this.retryMs = Math.min(this.retryMs * 2, MAX_RETRY_MS);
  }

  #reconnectNow(force) {
    if (this.stopped) return;
    const state = this.socket?.readyState;
    if (!force && (state === WebSocket.OPEN || state === WebSocket.CONNECTING)) return;
    this.retryMs = FIRST_RETRY_MS;
    this.connect();
  }

  #dropSocket() {
    const old = this.socket;
    this.socket = null;
    this.ready = false;
    if (old) old.close();
  }
}

export function getLastSeq(user) {
  return Number(localStorage.getItem(`lastSeq:${user}`) ?? 0);
}

export function rememberSeq(user, seq) {
  if (seq > getLastSeq(user)) localStorage.setItem(`lastSeq:${user}`, String(seq));
}
