// Client entry point: connects the UI, the connection and the protocols.
// Maintained by member 1; read it first to see how the client parts fit.
//
// Flow (docs/PROTOCOL.md section 5):
//   login form -> Connection.connect() -> HELLO/REGISTER -> WELCOME -> chat view
//   send form  -> SEND (shown as "sending...") -> ACK (shown as sent)
//   DELIVER    -> showMessage() -> RECEIVED back to the server

import { Connection, getLastSeq, rememberSeq } from "./connection.js";
import { FrameType, newId, nowMs } from "./frame.js";
import { getProtocol } from "./protocols/index.js";
import * as ui from "./ui.js";

let me = null;          // our username after login
let connection = null;
let rooms = [];
let onlineUsers = [];
let needsRegister = false;   // true until the server WELCOMEs a new account

ui.showLogin();

ui.onLogin((user, password, protocolName, isRegister) => {
  me = user;
  needsRegister = isRegister;
  connection = new Connection(getProtocol(protocolName), {
    onFrame: handleFrame,
    onStatus: (status) => ui.setStatus(`${status} (${protocolName})`),
    // First connect may be REGISTER; every reconnect after that is a HELLO.
    makeHello: () =>
      needsRegister
        ? { type: FrameType.REGISTER, user, password }
        : { type: FrameType.HELLO, user, password, last_seq: getLastSeq(user) },
  });
  connection.connect();
});

ui.onSend((to, text) => {
  const frame = { type: FrameType.SEND, id: newId(), to, text, ts: nowMs() };
  ui.showMessage({ ...frame, from: me }, me);   // show at once as "sending..."
  connection.send(frame);
});

ui.onJoin((room) => connection.send({ type: FrameType.JOIN, room }));

function handleFrame(frame) {
  switch (frame.type) {
    case FrameType.WELCOME:
      needsRegister = false;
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
      ui.setStatus(`Error ${frame.code}: ${frame.text}`);
      break;
    default:
      console.warn("unexpected frame", frame);
  }
}
