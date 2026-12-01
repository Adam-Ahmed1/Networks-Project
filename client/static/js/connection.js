// The client's side of the transport. Owner: member 1 (transport & reliability).
//
// Opens the WebSocket, encodes/decodes frames with the chosen protocol and -
// once the TODOs are done - makes the connection reliable:
//   * reconnects by itself after Wi-Fi drops or the phone sleeps
//   * keeps every SEND in an outbox until the server ACKs it, and resends after reconnecting
//   * remembers last_seq so HELLO can ask the server for everything missed
// See docs/PROTOCOL.md sections 5 and 6.

import { FrameType } from "./frame.js";

export class Connection {
  /**
   * @param protocol   object from protocols/index.js (json or text)
   * @param onFrame    called with every decoded frame from the server
   * @param onStatus   called with "connecting" | "online" | "offline"
   * @param makeHello  returns the HELLO (or REGISTER) frame to send right after connecting
   */
  constructor(protocol, { onFrame, onStatus, makeHello }) {
    this.protocol = protocol;
    this.onFrame = onFrame;
    this.onStatus = onStatus;
    this.makeHello = makeHello;
    this.socket = null;
  }

  connect() {
    const scheme = location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${scheme}//${location.host}/ws?proto=${this.protocol.name}`;
    this.onStatus("connecting");
    this.socket = new WebSocket(url);

    this.socket.addEventListener("open", () => {
      this.onStatus("online");
      this.#write(this.makeHello());
      // TODO(M1): after HELLO, resend every frame still in the outbox.
    });

    this.socket.addEventListener("message", (event) => {
      let frame;
      try {
        frame = this.protocol.decode(event.data);
      } catch (error) {
        console.error("could not decode frame from server", error, event.data);
        return;
      }
      this.onFrame(frame);
    });

    this.socket.addEventListener("close", () => {
      this.onStatus("offline");
      // TODO(M1): reconnect automatically: wait 1 s, then 2 s, 4 s ... up to 10 s
      //   between tries, and reset the wait after a successful connect.
      //   Also reconnect right away on window "online" and on
      //   document "visibilitychange" (phone screen turned back on).
    });
  }

  /** Send a frame. SEND frames must survive disconnects (outbox). */
  send(frame) {
    if (frame.type === FrameType.SEND) {
      // TODO(M1): add `frame` to the outbox (saved in localStorage) BEFORE sending.
    }
    if (this.socket?.readyState === WebSocket.OPEN) {
      this.#write(frame);
    }
  }

  /** The server ACKed the SEND with this id: it is stored, stop resending it. */
  acknowledge(id) {
    // TODO(M1): remove `id` from the outbox.
  }

  #write(frame) {
    this.socket.send(this.protocol.encode(frame));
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
