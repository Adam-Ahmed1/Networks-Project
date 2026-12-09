// Client entry point: wires the UI, the connection and the protocols. Owner: M1.

import { Connection, getLastSeq, rememberSeq } from "./connection.js";
import { FrameType, newId, nowMs } from "./frame.js";
import { getProtocol } from "./protocols/index.js";
import * as ui from "./ui.js";

let me = null;
let connection = null;
let rooms = [];
let onlineUsers = [];
let needsRegister = false;
let welcomed = false;

// Retrying these with the same name and password would fail forever.
const LOGIN_ERRORS = new Set(["AUTH_FAILED", "USER_EXISTS", "BAD_NAME"]);

ui.showLogin();

ui.onLogin((user, password, protocolName, isRegister) => {
  connection?.stop();
  me = user;
  needsRegister = isRegister;
  welcomed = false;
  connection = new Connection(getProtocol(protocolName), {
    user,
    onFrame: handleFrame,
    onStatus: (status) => ui.setStatus(`${status} (${protocolName})`),
    makeHello: () =>
      needsRegister
        ? { type: FrameType.REGISTER, user, password }
        : { type: FrameType.HELLO, user, password, last_seq: getLastSeq(user) },
  });
  connection.connect();
});

ui.onSend((to, text) => {
  const frame = { type: FrameType.SEND, id: newId(), to, text, ts: nowMs() };
  ui.showMessage({ ...frame, from: me }, me);   // shown at once as "sending..."
  connection.send(frame);
});

ui.onJoin((room) => connection.send({ type: FrameType.JOIN, room }));

function handleFrame(frame) {
  switch (frame.type) {
    case FrameType.WELCOME:
      needsRegister = false;
      welcomed = true;
      rooms = frame.rooms;
      ui.showChat(frame.user);
      ui.setConversations(onlineUsers, rooms, me);
      break;
    case FrameType.PRESENCE:
      onlineUsers = frame.users;
      ui.setConversations(onlineUsers, rooms, me);
      break;
    case FrameType.ACK:
      connection.acknowledge(frame.id);
      ui.markSent(frame.id, frame.seq);
      break;
    case FrameType.DELIVER:
      ui.showMessage(frame, me);   // same id twice only updates the line
      rememberSeq(me, frame.seq);
      connection.send({ type: FrameType.RECEIVED, seq: frame.seq });
      break;
    case FrameType.ERROR:
      // After WELCOME, BAD_NAME means a bad room name, not a failed login.
      if (frame.code === "AUTH_FAILED" || (!welcomed && LOGIN_ERRORS.has(frame.code))) {
        connection.stop();
      }
      ui.setStatus(`Error ${frame.code}: ${frame.text}`);
      break;
    default:
      console.warn("unexpected frame", frame);
  }
}
