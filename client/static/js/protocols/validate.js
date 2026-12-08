// The last step of both decoders. Owner: member 2 (protocols).
// Same checks as build_frame() in server/protocols/base.py, so the phone and the
// server accept and reject the same frames.

import { BODY_FIELD, FIELD_ORDER, INT_FIELDS, LIST_FIELDS } from "../frame.js";

const MAX_TEXT_LENGTH = 2000; // same as server/core/frame.py

/** True if `type` is a real frame type (not e.g. "toString", which every object has). */
const isKnownType = (type) =>
  typeof type === "string" && Object.prototype.hasOwnProperty.call(FIELD_ORDER, type);

/** Check the parsed fields and return a clean frame object; extra fields are dropped. */
export function buildFrame(type, fields) {
  if (!isKnownType(type)) throw new Error(`unknown frame type ${type}`);
  const frame = { type };
  for (const name of FIELD_ORDER[type]) {
    const value = fields[name];
    let ok;
    if (INT_FIELDS.has(name)) ok = Number.isSafeInteger(value);
    else if (LIST_FIELDS.has(name)) ok = Array.isArray(value) && value.every((v) => typeof v === "string");
    else ok = typeof value === "string";
    if (!ok) throw new Error(`${type}: field ${name} is missing or has the wrong type`);
    frame[name] = value;
  }
  // [...text] counts characters like Python does; text.length would count an emoji twice.
  if (BODY_FIELD in frame && [...frame[BODY_FIELD]].length > MAX_TEXT_LENGTH) {
    throw new Error("text is too long");
  }
  return frame;
}
