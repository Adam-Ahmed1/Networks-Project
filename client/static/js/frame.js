// Frame types and helpers shared by the whole client.
//
// On the client a frame is a plain object: the `type` plus its fields, e.g.
//   { type: "SEND", id: "9b1c...", to: "bob", text: "hi", ts: 1764547200000 }
//
// This file is part of the shared contract (docs/PROTOCOL.md). It must match
// server/core/frame.py. Change it only with the whole team's agreement.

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

// Fields that are integers / lists of strings. Everything else is a string.
// The text protocol needs these to turn header values back into the right type.
export const INT_FIELDS = new Set(["seq", "last_seq", "ts"]);
export const LIST_FIELDS = new Set(["rooms", "users"]);

// The only free-form field. The text protocol sends it as the body.
export const BODY_FIELD = "text";

// Field order per type, used by encoders (docs/PROTOCOL.md section 2).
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

/** True if `name` is a room ("#general"), false if it is a user. */
export function isRoom(name) {
  return name.startsWith("#");
}

/**
 * A new random message id (16 bytes as 32 hex characters).
 * We do not use crypto.randomUUID() because browsers only allow it on HTTPS or
 * localhost, and the phones open the app over plain http://<laptop-ip>:5000.
 * crypto.getRandomValues() works everywhere.
 */
export function newId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

/** Current time in milliseconds since 1970, the unit of the `ts` field. */
export function nowMs() {
  return Date.now();
}
