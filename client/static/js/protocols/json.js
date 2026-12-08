// Protocol A: JSON. Owner: member 2 (protocols).
// Must produce/accept exactly what server/protocols/json_proto.py does
// (docs/PROTOCOL.md section 3).

import { buildFrame } from "./validate.js";

export const jsonProtocol = {
  name: "json",

  /** frame object -> text for one WebSocket message */
  encode(frame) {
    return JSON.stringify(frame); // the frame object is already flat
  },

  /** text from one WebSocket message -> frame object; throw an Error if invalid */
  decode(raw) {
    const message = JSON.parse(raw);
    if (message === null || typeof message !== "object" || Array.isArray(message)) {
      throw new Error("expected a JSON object");
    }
    return buildFrame(message.type, message);
  },
};
