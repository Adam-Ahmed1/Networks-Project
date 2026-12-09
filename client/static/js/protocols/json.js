// Protocol A: JSON, same output as server/protocols/json_proto.py. Owner: M2.

import { buildFrame } from "./validate.js";

export const jsonProtocol = {
  name: "json",

  encode(frame) {
    return JSON.stringify(frame);
  },

  decode(raw) {
    const message = JSON.parse(raw);
    if (message === null || typeof message !== "object" || Array.isArray(message)) {
      throw new Error("expected a JSON object");
    }
    return buildFrame(message.type, message);
  },
};
