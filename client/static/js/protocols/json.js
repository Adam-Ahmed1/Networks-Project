// Protocol A: JSON. Owner: member 2 (protocols).
// Must produce/accept exactly what server/protocols/json_proto.py does
// (docs/PROTOCOL.md section 3).

export const jsonProtocol = {
  name: "json",

  /** frame object -> text for one WebSocket message */
  encode(frame) {
    // TODO(M2): JSON.stringify(frame) - the frame object is already flat.
    throw new Error("TODO(M2): jsonProtocol.encode");
  },

  /** text from one WebSocket message -> frame object; throw an Error if invalid */
  decode(raw) {
    // TODO(M2): JSON.parse(raw); it must be an object with a string `type`.
    throw new Error("TODO(M2): jsonProtocol.decode");
  },
};
