// Client protocols; names must match the server's (?proto=<name>). Owner: M2.

import { jsonProtocol } from "./json.js";
import { textProtocol } from "./text.js";

const PROTOCOLS = { [jsonProtocol.name]: jsonProtocol, [textProtocol.name]: textProtocol };

export function getProtocol(name) {
  const protocol = PROTOCOLS[name];
  if (!protocol) throw new Error(`unknown protocol ${name}`);
  return protocol;
}
