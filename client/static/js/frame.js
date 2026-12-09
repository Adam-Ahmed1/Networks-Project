// Frame types and helpers. Shared contract, must match server/core/frame.py. Owner: team.

export const FrameType = Object.freeze({
  // client -> server
  REGISTER: "REGISTER",
  HELLO: "HELLO",
  SEND: "SEND",
  RECEIVED: "RECEIVED",
  JOIN: "JOIN",
  // server -> client
  WELCOME: "WELCOME",
  ACK: "ACK",
  DELIVER: "DELIVER",
  PRESENCE: "PRESENCE",
  ERROR: "ERROR",
});

export const INT_FIELDS = new Set(["seq", "last_seq", "ts"]);
export const LIST_FIELDS = new Set(["rooms", "users"]);   // every other field is a string

export const BODY_FIELD = "text";

export const FIELD_ORDER = Object.freeze({
  REGISTER: ["user", "password"],
  HELLO: ["user", "password", "last_seq"],
  SEND: ["id", "to", "text", "ts"],
  RECEIVED: ["seq"],
  JOIN: ["room"],
  WELCOME: ["user", "rooms"],
  ACK: ["id", "seq"],
  DELIVER: ["seq", "id", "from", "to", "text", "ts"],
  PRESENCE: ["users"],
  ERROR: ["code", "text"],
});

export const USERNAME_RE = /^[A-Za-z0-9_-]{1,24}$/;
export const ROOM_RE = /^#[A-Za-z0-9_-]{1,24}$/;

export function isRoom(name) {
  return name.startsWith("#");
}

// crypto.randomUUID() needs HTTPS; getRandomValues() also works over plain http.
export function newId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export function nowMs() {
  return Date.now();
}
