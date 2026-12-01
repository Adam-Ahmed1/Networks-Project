// Protocol B: our custom text protocol. Owner: member 2 (protocols).
// Must produce/accept exactly what server/protocols/text_proto.py does
// (docs/PROTOCOL.md section 4):
//
//   SEND id=9b1c0e7a4f2d4c61 to=bob ts=1764547200000 len=6\nhi bob
//
// Hints:
//  - field order: FIELD_ORDER[type] from ../frame.js; skip BODY_FIELD in the header
//  - encode a value: encodeURIComponent(v).replace(/[!'()*]/g,
//        (c) => "%" + c.charCodeAt(0).toString(16).toUpperCase())
//  - len = UTF-8 byte count: new TextEncoder().encode(text).length
//    (NOT text.length - Arabic letters and emoji take more than one byte)
//  - decode values with decodeURIComponent; INT_FIELDS -> Number, LIST_FIELDS -> split(",")

// eslint-disable-next-line no-unused-vars
import { BODY_FIELD, FIELD_ORDER, INT_FIELDS, LIST_FIELDS } from "../frame.js";

export const textProtocol = {
  name: "text",

  /** frame object -> text for one WebSocket message */
  encode(frame) {
    throw new Error("TODO(M2): textProtocol.encode");
  },

  /** text from one WebSocket message -> frame object; throw an Error if invalid */
  decode(raw) {
    throw new Error("TODO(M2): textProtocol.decode");
  },
};
