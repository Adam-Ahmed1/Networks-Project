// Protocol B: custom text, same output as server/protocols/text_proto.py. Owner: M2.
import { BODY_FIELD, FIELD_ORDER, INT_FIELDS, LIST_FIELDS } from "../frame.js";
import { buildFrame } from "./validate.js";

// Also encode ! ' ( ) *, like Python's quote().
const encodeValue = (value) =>
  encodeURIComponent(value).replace(/[!'()*]/g, (c) => "%" + c.charCodeAt(0).toString(16).toUpperCase());

// UTF-8 bytes, not characters.
const byteLength = (text) => new TextEncoder().encode(text).length;

export const textProtocol = {
  name: "text",

  encode(frame) {
    const header = [frame.type];
    for (const name of FIELD_ORDER[frame.type]) {
      if (name === BODY_FIELD) continue;
      const value = frame[name];
      let encoded;
      if (INT_FIELDS.has(name)) encoded = String(value);
      else if (LIST_FIELDS.has(name)) encoded = value.map(encodeValue).join(",");
      else encoded = encodeValue(value);
      header.push(`${name}=${encoded}`);
    }
    const body = frame[BODY_FIELD];
    if (body === undefined) return `${header.join(" ")}\n`;
    header.push(`len=${byteLength(body)}`);
    return `${header.join(" ")}\n${body}`;
  },

  decode(raw) {
    const newline = raw.indexOf("\n"); // the body may contain more
    if (newline < 0) throw new Error("missing newline after the header");
    const [type, ...pairs] = raw.slice(0, newline).split(" ");
    const body = raw.slice(newline + 1);

    const values = new Map(); // Map, so "__proto__" is harmless
    for (const pair of pairs) {
      const equals = pair.indexOf("=");
      if (equals < 1) throw new Error(`header part ${pair} is not key=value`);
      const key = pair.slice(0, equals);
      if (values.has(key)) throw new Error(`field ${key} appears twice`);
      values.set(key, pair.slice(equals + 1));
    }
    if (values.has(BODY_FIELD)) throw new Error("text must be sent as the body");

    const length = values.get("len");
    values.delete("len");

    const fields = Object.fromEntries(
      [...values].map(([key, value]) => {
        if (INT_FIELDS.has(key)) {
          if (!/^-?[0-9]{1,16}$/.test(value)) throw new Error(`field ${key} must be an integer`);
          return [key, Number(value)];
        }
        if (LIST_FIELDS.has(key)) {
          return [key, value ? value.split(",").map(decodeURIComponent) : []];
        }
        return [key, decodeURIComponent(value)];
      }),
    );

    if (length === undefined) {
      if (body) throw new Error("body without len");
    } else {
      if (!/^[0-9]{1,9}$/.test(length) || Number(length) !== byteLength(body)) {
        throw new Error("len does not match the body");
      }
      fields[BODY_FIELD] = body;
    }
    return buildFrame(type, fields);
  },
};
