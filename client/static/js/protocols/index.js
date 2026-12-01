// Registry of client-side protocols. Must offer the same names as the server
// (server/protocols/__init__.py), because the name goes into the socket URL:
//   ws://<server>/ws?proto=<name>

import { jsonProtocol } from "./json.js";
import { textProtocol } from "./text.js";

const PROTOCOLS = { [jsonProtocol.name]: jsonProtocol, [textProtocol.name]: textProtocol };

/** The protocol called `name` ("json" or "text"). Throws for an unknown name. */
export function getProtocol(name) {
  const protocol = PROTOCOLS[name];
  if (!protocol) throw new Error(`unknown protocol ${name}`);
  return protocol;
}
