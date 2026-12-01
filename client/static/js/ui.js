// Everything the user sees. Owner: member 3 (user interface).
//
// This file only touches the page (DOM). It never talks to the socket: it gets
// data from app.js and reports what the user did through the on*() callbacks.
// The minimal versions below just make the skeleton usable; replace them with
// the real interface.

const $ = (selector) => document.querySelector(selector);

// id -> <li>, so a message that is shown again (our own message coming back as
// DELIVER, or a resend) updates the existing line instead of appearing twice.
const shownMessages = new Map();

export function showLogin() {
  $("#login-view").hidden = false;
  $("#chat-view").hidden = true;
}

export function showChat(username) {
  $("#login-view").hidden = true;
  $("#chat-view").hidden = false;
  $("#me").textContent = username;
}

export function setStatus(text) {
  $("#status").textContent = text;
}

/**
 * Fill the list of people/rooms you can write to.
 * TODO(M3): a real conversation list (online dot, unread count, last message),
 *   and include users you have history with even when they are offline.
 */
export function setConversations(onlineUsers, rooms, me) {
  const select = $("#to");
  const previous = select.value;
  const names = [...rooms, ...onlineUsers.filter((u) => u !== me)];
  select.replaceChildren(...names.map((name) => new Option(name, name)));
  if (names.includes(previous)) select.value = previous;
}

/**
 * Show a message, or update it if its id is already shown.
 * @param msg  {id, from, to, text, ts, seq?}  (seq is missing until the server ACKs)
 * TODO(M3): one separate chat log per conversation (the spec's "distinct chat
 *   logs for different users"), bubbles left/right, time, a "sent" tick when
 *   seq is known, and keep the list sorted by seq.
 */
export function showMessage(msg, me) {
  let line = shownMessages.get(msg.id);
  if (!line) {
    line = document.createElement("li");
    shownMessages.set(msg.id, line);
    $("#messages").append(line);
  }
  const state = msg.seq ? "" : " (sending...)";
  line.textContent = `[${msg.to}] ${msg.from === me ? "me" : msg.from}: ${msg.text}${state}`;
}

/** The server stored our message: show it as sent. */
export function markSent(id, seq) {
  const line = shownMessages.get(id);
  if (line) line.textContent = line.textContent.replace(" (sending...)", "");
}

// ---------- user actions ----------

/** handler(user, password, protocolName, isRegister) */
export function onLogin(handler) {
  const form = $("#login-form");
  const submit = (isRegister) => {
    const data = new FormData(form);
    handler(data.get("user").trim(), data.get("password"), data.get("proto"), isRegister);
  };
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    submit(event.submitter?.value === "register");
  });
}

/** handler(to, text) */
export function onSend(handler) {
  const form = $("#send-form");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const to = $("#to").value;
    const text = form.elements.namedItem("text").value.trim();
    if (!to || !text) return;
    handler(to, text);
    form.reset();
  });
}

/** handler(roomName)  e.g. "#general" */
export function onJoin(handler) {
  const form = $("#join-form");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    let room = form.elements.namedItem("room").value.trim();
    if (!room) return;
    if (!room.startsWith("#")) room = `#${room}`;
    handler(room);
    form.reset();
  });
}
