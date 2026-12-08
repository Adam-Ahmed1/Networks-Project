// The client's side of the transport. Owner: member 1 (transport & reliability).
//
// Opens the WebSocket, encodes/decodes frames with the chosen protocol and
// makes the connection reliable:
//   * reconnects by itself after Wi-Fi drops or the phone sleeps
//   * keeps every SEND in an outbox until the server ACKs it, and resends after reconnecting
//   * remembers last_seq so HELLO can ask the server for everything missed
// See docs/PROTOCOL.md sections 5 and 6.

import { FrameType } from "./frame.js";

const FIRST_RETRY_MS = 1000;   // first wait before reconnecting
const MAX_RETRY_MS = 10000;    // the wait doubles up to this

export class Connection {
  /**
   * @param protocol   object from protocols/index.js (json or text)
   * @param user       our username; the outbox is stored per user
   * @param onFrame    called with every decoded frame from the server
   * @param onStatus   called with "connecting" | "online" | "offline"
   * @param makeHello  returns the HELLO (or REGISTER) frame to send right after connecting
   */
  constructor(protocol, { user, onFrame, onStatus, makeHello }) {
    this.protocol = protocol;
    this.onFrame = onFrame;
    this.onStatus = onStatus;
    this.makeHello = makeHello;
    this.outboxKey = `outbox:${user}`;
    this.socket = null;
    this.ready = false;        // true once the server WELCOMEd us on the current socket
    this.stopped = false;      // true after stop(): never reconnect again
    this.retryMs = FIRST_RETRY_MS;
    this.retryTimer = null;

    // The phone got its network back (e.g. airplane mode off). The old socket
    // may look open but be dead, so always start a fresh one.
    window.addEventListener("online", () => this.#reconnectNow(true));
    // The screen turned back on or the tab came to the front. Phones often
    // drop sockets while asleep, so reconnect now if ours is gone.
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

    // Every handler first checks that `socket` is still the current one.
    // A replaced socket can still fire events later, and they must be ignored.
    socket.addEventListener("open", () => {
      if (socket !== this.socket) return;
      this.retryMs = FIRST_RETRY_MS;   // connected: the next drop starts from 1 s again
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
        // Logged in on this socket. Resend only now, not right after HELLO:
        // if HELLO failed, the SENDs would just come back as NOT_LOGGED_IN.
        // (WELCOME also answers JOIN, hence the `ready` check: flush once per socket.)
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

  /** Close for good, e.g. after a wrong password, so we do not retry forever. */
  stop() {
    this.stopped = true;
    clearTimeout(this.retryTimer);
    this.retryTimer = null;
    this.#dropSocket();
  }

  /** Send a frame. SEND frames must survive disconnects (outbox). */
  send(frame) {
    if (frame.type === FrameType.SEND) {
      // Saved BEFORE sending: if the page reloads or the socket dies right
      // now, the message is still on the phone and goes out on the next login.
      const outbox = this.#readOutbox();
      if (!outbox.some((f) => f.id === frame.id)) outbox.push(frame);
      this.#writeOutbox(outbox);
    }
    // Before WELCOME the server would refuse anything but HELLO/REGISTER.
    // A SEND typed now waits in the outbox and goes out when WELCOME arrives.
    if (this.ready && this.socket?.readyState === WebSocket.OPEN) {
      this.#write(frame);
    }
  }

  /** The server ACKed the SEND with this id: it is stored, stop resending it. */
  acknowledge(id) {
    this.#writeOutbox(this.#readOutbox().filter((f) => f.id !== id));
  }

  // ---------- private ----------

  #write(frame) {
    this.socket.send(this.protocol.encode(frame));
  }

  /** Resend everything not ACKed yet, oldest first. The ids are unchanged, so
   *  a message the server already stored is only re-ACKed, never shown twice. */
  #flushOutbox() {
    for (const frame of this.#readOutbox()) this.#write(frame);
  }

  #readOutbox() {
    try {
      return JSON.parse(localStorage.getItem(this.outboxKey)) ?? [];
    } catch {
      return [];   // corrupted entry: start empty rather than break sending
    }
  }

  #writeOutbox(frames) {
    localStorage.setItem(this.outboxKey, JSON.stringify(frames));
  }

  /** Wait 1 s, 2 s, 4 s, 8 s, then 10 s between tries, so a server that is
   *  down is not flooded, but a short Wi-Fi drop is still fixed quickly. */
  #scheduleReconnect() {
    if (this.stopped || this.retryTimer) return;
    this.retryTimer = setTimeout(() => {
      this.retryTimer = null;
      this.connect();
    }, this.retryMs);
    this.retryMs = Math.min(this.retryMs * 2, MAX_RETRY_MS);
  }

  /** Reconnect without waiting for the backoff timer.
   *  force = also replace a socket that still looks open or is connecting. */
  #reconnectNow(force) {
    if (this.stopped) return;
    const state = this.socket?.readyState;
    if (!force && (state === WebSocket.OPEN || state === WebSocket.CONNECTING)) return;
    this.retryMs = FIRST_RETRY_MS;
    this.connect();
  }

  /** Forget the current socket and close it. Its late events are ignored. */
  #dropSocket() {
    const old = this.socket;
    this.socket = null;
    this.ready = false;
    if (old) old.close();
  }
}

/** Biggest seq this device has shown for `user` (0 on a new device). */
export function getLastSeq(user) {
  return Number(localStorage.getItem(`lastSeq:${user}`) ?? 0);
}

/** Remember `seq` if it is bigger than the stored one. */
export function rememberSeq(user, seq) {
  if (seq > getLastSeq(user)) localStorage.setItem(`lastSeq:${user}`, String(seq));
}
