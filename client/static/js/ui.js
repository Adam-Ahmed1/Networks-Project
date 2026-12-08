// Everything the user sees. Owner: member 3 (user interface).
//
// This file only touches the page (DOM). It never talks to the socket: it gets
// data from app.js and reports what the user did through the on*() callbacks.
// The exported function names and arguments are the team contract with app.js
// and have NOT changed:
//   showLogin, showChat(user), setStatus(text), setConversations(online, rooms, me),
//   showMessage(msg, me), markSent(id, seq), onLogin(fn), onSend(fn), onJoin(fn)
//
// Main ideas:
//  * one log per conversation: a user ("bob") or a room ("#team"). A message
//    belongs to the room in `to`, or to the other person of a one-to-one chat.
//  * a message id is shown once; a second copy (our own SEND coming back as
//    DELIVER, or a resend) only updates the existing line.
//  * messages are written with textContent only, so every character shows
//    exactly as typed (quotes, braces, \n, \t, Arabic, emoji).
//  * the logs are cached in localStorage per user, because after a reload the
//    server only sends what is newer than last_seq, not the whole history.
//  * layout settings (theme, classic list) are saved in localStorage too.

import { isRoom, ROOM_RE, USERNAME_RE } from "./frame.js";

const BRAND = "𝓔𝓻8𝔂";
const SETTINGS_KEY = "er8y:settings";
const LAST_LOGIN_KEY = "er8y:last-login";
const stateKey = (user) => `er8y:state:${user}`;
const PROTO_NAME = { json: "JSON", text: "Custom text" };
const ERROR_TEXT = {
  AUTH_FAILED: "Wrong username or password. Try again.",
  USER_EXISTS: "That username is taken. Try another one.",
  BAD_NAME: "Usernames use letters, numbers, _ and - (up to 24 characters).",
  NOT_LOGGED_IN: "You are not logged in. Log in again.",
  BAD_FRAME: "The server could not read that message.",
};
const touchDevice = matchMedia("(pointer: coarse)").matches;

const $ = (selector, root = document) => root.querySelector(selector);
const NS = "http://www.w3.org/2000/svg";

// ---------- small DOM helpers (text always goes through textContent) ----------

function el(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key === "text") node.textContent = value;
    else if (key === "class") node.className = value;
    else if (key === "style") node.style.cssText = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...kids.flat().filter((kid) => kid != null && kid !== false));
  return node;
}

function ic(name, extra = "") {
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("class", `ic ${extra}`.trim());
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(NS, "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

function hue(name) {
  let h = 0;
  for (const ch of name) h = (h * 31 + ch.charCodeAt(0)) % 360;
  return h;
}

/** Round avatar: initials in a color made from the name; "#" for rooms. */
function avatar(name, { online = false, size = "" } = {}) {
  const room = isRoom(name);
  return el("div", {
    class: `av${room ? " room" : ""}${size ? ` ${size}` : ""}${online ? " on" : ""}`,
    style: `--h:${hue(name)}`,
    "aria-hidden": "true",
    text: room ? "#" : name.slice(0, 2).toUpperCase(),
  });
}

// ---------- time ----------

const timeFmt = new Intl.DateTimeFormat([], { hour: "2-digit", minute: "2-digit" });
const clock = (ts) => timeFmt.format(ts || Date.now());
const dayKey = (ts) => new Date(ts || Date.now()).toDateString();
function daysAgo(ts) {
  const then = new Date(new Date(ts || Date.now()).toDateString());
  return Math.round((new Date(new Date().toDateString()) - then) / 86400000);
}
function dayLabel(ts) {
  const n = daysAgo(ts);
  if (n === 0) return "Today";
  if (n === 1) return "Yesterday";
  return new Date(ts).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
}
function listTime(ts) {
  const n = daysAgo(ts);
  if (n === 0) return clock(ts);
  if (n === 1) return "Yesterday";
  return new Date(ts).toLocaleDateString([], { day: "numeric", month: "short" });
}

// ---------- storage (always in try/catch: it can be full or blocked) ----------

function read(key) {
  try { return JSON.parse(localStorage.getItem(key)); } catch { return null; }
}
function write(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* the chat still works */ }
}

const settings = { theme: "system", layout: "modern", avatars: "all", ...(read(SETTINGS_KEY) ?? {}) };
function applySettings() {
  const root = document.documentElement;
  if (settings.theme === "system") delete root.dataset.theme;
  else root.dataset.theme = settings.theme;
  root.dataset.layout = settings.layout;
  write(SETTINGS_KEY, settings);
  if (active) renderLog();      // the avatar setting changes how bubbles look
  renderList();
}

// ---------- state ----------

let me = null;
let chatStarted = false;
let online = [];                 // usernames online now (from PRESENCE)
let rooms = [];                  // rooms we are a member of (from WELCOME)
let active = null;               // the open conversation, or null
let tab = "all";                 // "all" | "people" | "rooms"
let query = "";                  // list search text
let pendingRoom = null;          // room we just asked to join; open it when WELCOME lists it
let quietUntil = 0;              // history of a new device is not "unread"
let convPushed = false;          // a browser-history entry exists for the open chat
let lastDay = "";                // day of the last bubble drawn (for date chips)
let net = { state: "offline", proto: "" };
let loginBusy = false;

const convs = new Map();         // name -> { name, room, msgs: [...], unread, muted }
const byId = new Map();          // message id -> message
const rows = new Map();          // message id -> element in the open log

function conv(name) {
  let c = convs.get(name);
  if (!c) {
    c = { name, room: isRoom(name), msgs: [], unread: 0, muted: false };
    convs.set(name, c);
  }
  return c;
}
/** The conversation a message belongs to. */
const convOf = (m) => (isRoom(m.to) ? m.to : m.from === me ? m.to : m.from);
/** Order: by server seq; messages not stored yet (no seq) go last, by time. */
const bySeq = (a, b) => (a.seq || Infinity) - (b.seq || Infinity) || a.ts - b.ts;

let saveTimer = 0;
function save() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    if (!me) return;
    const msgs = [], unread = {}, muted = {};
    for (const c of convs.values()) {
      if (c.unread) unread[c.name] = c.unread;
      if (c.muted) muted[c.name] = true;
      // only stored messages (with a seq) are cached; the outbox owns the rest
      for (const m of c.msgs) if (m.seq) msgs.push({ id: m.id, from: m.from, to: m.to, text: m.text, ts: m.ts, seq: m.seq });
    }
    msgs.sort((a, b) => a.seq - b.seq);
    write(stateKey(me), { v: 1, msgs: msgs.slice(-1000), unread, muted });
  }, 300);
}

function restore() {
  const saved = read(stateKey(me));
  if (!saved || saved.v !== 1) return false;
  for (const m of saved.msgs ?? []) addMessage(m);
  for (const [name, n] of Object.entries(saved.unread ?? {})) conv(name).unread = n;
  for (const name of Object.keys(saved.muted ?? {})) conv(name).muted = true;
  return true;
}

/** Add a message to its conversation. Returns { msg, isNew }. */
function addMessage(raw) {
  const old = byId.get(raw.id);
  if (old) {
    if (raw.seq && !old.seq) old.seq = raw.seq;
    return { msg: old, isNew: false };
  }
  const m = { id: raw.id, from: raw.from, to: raw.to, text: raw.text, ts: raw.ts || Date.now(), seq: raw.seq || 0 };
  const c = conv(convOf(m));
  byId.set(m.id, m);
  let i = c.msgs.length;
  while (i > 0 && bySeq(c.msgs[i - 1], m) > 0) i--;
  c.msgs.splice(i, 0, m);
  return { msg: m, isNew: true };
}

// ---------- login ----------

export function showLogin() {
  $("#login-view").hidden = false;
  $("#chat-view").hidden = true;
  $("#login-form").elements.namedItem("user").focus();
}

function showLoginError(text) {
  const box = $("#login-error");
  box.textContent = text;
  box.hidden = false;
}

/** handler(user, password, protocolName, isRegister) */
export function onLogin(handler) {
  const form = $("#login-form");
  const last = read(LAST_LOGIN_KEY);
  if (last) {
    form.elements.namedItem("user").value = last.user ?? "";
    for (const radio of form.elements.namedItem("proto")) radio.checked = radio.value === last.proto;
  }
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (loginBusy) return;
    const data = new FormData(form);
    const user = String(data.get("user")).trim();
    const proto = String(data.get("proto"));
    if (!USERNAME_RE.test(user)) {
      showLoginError(ERROR_TEXT.BAD_NAME);
      return;
    }
    $("#login-error").hidden = true;
    write(LAST_LOGIN_KEY, { user, proto });
    loginBusy = true;
    setTimeout(() => { loginBusy = false; }, 6000);   // allow a retry if the server never answers
    handler(user, String(data.get("password")), proto, event.submitter?.value === "register");
  });
}

// ---------- status and errors ----------

/** app.js sends "online (json)", "offline (text)", "connecting (json)" or "Error CODE: text". */
export function setStatus(text) {
  const state = /^(connecting|online|offline) \((\w+)\)$/.exec(text);
  const error = /^Error (\w+): ([\s\S]*)$/.exec(text);
  if (state) {
    net = { state: state[1], proto: state[2] };
    renderNet();
  } else if (error) {
    showError(error[1], error[2]);
  } else {
    $("#status").textContent = text;
  }
}

function showError(code, serverText) {
  const message = ERROR_TEXT[code] ?? serverText;
  pendingRoom = null;
  loginBusy = false;
  if (!$("#login-view").hidden) showLoginError(message);
  else toast(message);
}

function renderNet() {
  const proto = PROTO_NAME[net.proto] ? ` (${PROTO_NAME[net.proto]})` : "";
  const word = { online: "connected", connecting: "connecting…", offline: "offline" }[net.state];
  $("#status").textContent = `${word}${proto}`;
  const banner = {
    offline: "You are offline. Messages send again when the connection is back.",
    connecting: "Connecting…",
  }[net.state];
  for (const node of document.querySelectorAll(".netbanner")) {
    node.hidden = !banner;
    node.textContent = banner ?? "";
  }
  $("#login-status").textContent = net.state === "connecting" ? "Connecting…" : "";
}

let toastTimer = 0;
function toast(text) {
  const box = $("#toast");
  box.textContent = text;
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, 3500);
}

// ---------- entering the chat ----------

export function showChat(username) {
  $("#login-view").hidden = true;
  $("#chat-view").hidden = false;
  loginBusy = false;
  // WELCOME also arrives after every reconnect and after JOIN: only start once per user.
  if (chatStarted && me === username) return;
  me = username;
  chatStarted = true;
  convs.clear(); byId.clear(); rows.clear();
  active = null;
  const restored = restore();
  quietUntil = restored ? 0 : Date.now() + 2500;   // new device: the synced history is not "unread"
  renderList();
}

/**
 * The people and rooms you can write to.
 * online = usernames online now, rooms = our rooms, user = our own name.
 */
export function setConversations(onlineUsers, roomList, user) {
  me = me ?? user;
  online = [...onlineUsers];
  rooms = [...roomList];
  if (pendingRoom && rooms.includes(pendingRoom)) {
    const name = pendingRoom;
    pendingRoom = null;
    openConv(name);
  }
  renderList();
  if (active) renderHeader();
}

// ---------- messages ----------

/**
 * Show a message, or update it if its id is already shown.
 * msg = {id, from, to, text, ts, seq?}  (seq is missing until the server ACKs)
 */
export function showMessage(msg, user) {
  me = me ?? user;
  const { msg: m, isNew } = addMessage(msg);
  const c = conv(convOf(m));
  const visible = document.visibilityState === "visible";
  if (isNew && m.from !== me && Date.now() >= quietUntil && !(active === c.name && visible)) c.unread++;
  if (active === c.name) {
    if (isNew) insertRow(m);
    else refreshRow(c, m);
  }
  save();
  renderList();
}

/** The server stored our message: show it as sent. */
export function markSent(id, seq) {
  const m = byId.get(id);
  if (!m) return;
  if (!m.seq) m.seq = seq;
  if (active === convOf(m)) refreshRow(conv(active), m);
  save();
}

/** After a message got its seq: redraw its line, or the whole log if its place changed. */
function refreshRow(c, m) {
  const before = c.msgs.indexOf(m);
  c.msgs.sort(bySeq);
  if (c.msgs.indexOf(m) !== before) { renderLog(); return; }
  const old = rows.get(m.id);
  if (!old) return;
  const fresh = bubble(m);
  old.replaceWith(fresh);
  rows.set(m.id, fresh);
  filterRow(fresh, m);
}

/**
 * One line of the log, like WhatsApp: the sender's avatar (and name in rooms) sits next to the
 * first message of a run from the same person; the next messages of the run line up beside it.
 */
function bubble(m) {
  const mine = m.from === me;
  const room = isRoom(m.to);
  const list = conv(convOf(m)).msgs;
  const prev = list[list.indexOf(m) - 1];
  const first = !prev || prev.from !== m.from || dayKey(prev.ts) !== dayKey(m.ts);
  const withAvatar = !mine && (room || settings.avatars === "all");
  const meta = mine && !m.seq
    ? el("div", { class: "meta" }, "sending…", ic("clock"))
    : el("div", { class: "meta" }, clock(m.ts), mine && ic("check"));
  const body = el("div", { class: `msg ${mine ? "out" : "in"}${m.seq ? "" : " pending"}` },
    !mine && room && first && el("div", { class: "who", text: m.from }),
    el("div", { class: "txt", dir: "auto", text: m.text }),
    meta);
  return el("div", { class: `mrow ${mine ? "out" : "in"}${first ? " first" : ""}`, "data-id": m.id },
    withAvatar && (first ? avatar(m.from, { size: "sm" }) : el("span", { class: "mgap" })),
    body);
}

function appendRow(m) {
  const box = $("#messages");
  const key = dayKey(m.ts);
  if (key !== lastDay) {
    box.append(el("div", { class: "day", text: dayLabel(m.ts) }));
    lastDay = key;
  }
  const node = bubble(m);
  rows.set(m.id, node);
  box.append(node);
  filterRow(node, m);
}

function insertRow(m) {
  const c = conv(active);
  const box = $("#messages");
  const nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 140;
  if (c.msgs.at(-1) === m) {
    appendRow(m);
    if (nearBottom || m.from === me) box.scrollTop = box.scrollHeight;
  } else {
    renderLog();   // an older message arrived late: put it in its place
  }
}

function renderLog() {
  const box = $("#messages");
  box.replaceChildren();
  rows.clear();
  lastDay = "";
  const c = convs.get(active);
  if (!c) return;
  for (const m of c.msgs) appendRow(m);
  box.scrollTop = box.scrollHeight;
}

function filterRow(node, m) {
  const q = $("#msg-search-input").value.trim().toLowerCase();
  node.hidden = Boolean(q) && !m.text.toLowerCase().includes(q);
}
function applyMsgSearch() {
  const q = $("#msg-search-input").value.trim();
  $("#messages").classList.toggle("searching", Boolean(q));
  for (const [id, node] of rows) filterRow(node, byId.get(id));
}

// ---------- the list: online strip, tabs, rows ----------

function listItems() {
  const names = new Set([...rooms, ...convs.keys()]);
  for (const user of online) names.add(user);
  names.delete(me);
  const items = [];
  for (const name of names) {
    const c = convs.get(name);
    items.push({
      name, room: isRoom(name), last: c?.msgs.at(-1), unread: c?.unread ?? 0,
      muted: Boolean(c?.muted), online: online.includes(name),
    });
  }
  const activity = (i) => (i.last ? i.last.seq || Number.MAX_SAFE_INTEGER : 0);
  return items.sort((a, b) => activity(b) - activity(a) || a.name.localeCompare(b.name));
}

const oneLine = (text) => text.replace(/\s+/g, " ").trim();

function row(i) {
  let preview;
  if (i.last) {
    const who = i.last.from === me ? "You: " : i.room ? `${i.last.from}: ` : "";
    preview = who + oneLine(i.last.text);
  } else {
    preview = i.room ? "No messages yet" : i.online ? "Online" : "Offline";
  }
  const badge = i.unread ? el("span", { class: `badge${i.muted ? " quiet" : ""}`, text: i.unread > 99 ? "99+" : String(i.unread) }) : null;
  return el("button", { class: `row${i.name === active ? " active" : ""}`, type: "button", onclick: () => openConv(i.name) },
    avatar(i.name, { online: i.online }),
    el("div", { class: "row-main" },
      el("div", { class: "row-name" }, el("span", { text: i.name }), i.muted && ic("bell-off", "small")),
      el("div", { class: "row-prev", text: preview })),
    el("div", { class: "row-side" }, el("span", { text: i.last ? listTime(i.last.ts) : "" }), badge));
}

const EMPTY_TEXT = {
  all: "No chats yet. Tap an online person above, or use the button to join a room.",
  people: "No one here yet. People who are online show up at the top.",
  rooms: "You have not joined a room yet. Use the button to join or create one.",
};

function renderList() {
  if (!chatStarted) return;
  const items = listItems();

  // unread totals on the tabs and in the browser tab title
  const sums = { all: 0, people: 0, rooms: 0 };
  for (const i of items) if (!i.muted) { sums.all += i.unread; sums[i.room ? "rooms" : "people"] += i.unread; }
  for (const button of document.querySelectorAll(".tab")) {
    const n = sums[button.dataset.tab];
    const dot = $(".tbadge", button);
    dot.hidden = !n;
    dot.textContent = n > 99 ? "99+" : String(n);
    button.classList.toggle("on", button.dataset.tab === tab);
    button.setAttribute("aria-selected", String(button.dataset.tab === tab));
  }
  document.title = `${sums.all ? `(${sums.all}) ` : ""}${BRAND}`;

  // the strip of people who are online now
  const people = online.filter((u) => u !== me);
  $("#strip").replaceChildren(...(people.length
    ? people.map((u) => el("button", { class: "strip-item", type: "button", "aria-label": `Chat with ${u}`, onclick: () => openConv(u) },
        avatar(u, { online: true }), el("span", { text: u })))
    : [el("p", { class: "strip-empty", text: "No one else is online" })]));

  // the list itself
  const q = query.trim().toLowerCase();
  let shown = items.filter((i) => !q || i.name.toLowerCase().includes(q) || (i.last && i.last.text.toLowerCase().includes(q)));
  let nodes = [];
  if (settings.layout === "classic") {
    for (const [title, wantRoom] of [["Rooms", true], ["People", false]]) {
      const group = shown.filter((i) => i.room === wantRoom);
      if (group.length) nodes.push(el("div", { class: "sect", text: title }), ...group.map(row));
    }
  } else {
    shown = shown.filter((i) => tab === "all" || (tab === "rooms") === i.room);
    nodes = shown.map(row);
  }
  $("#conv-list").replaceChildren(...(nodes.length ? nodes : [el("div", { class: "row-empty", text: q ? "No chats match your search." : EMPTY_TEXT[settings.layout === "classic" ? "all" : tab] })]));
}

// ---------- opening and closing a conversation ----------

function renderHeader() {
  const c = conv(active);
  const isOn = !c.room && online.includes(active);
  $("#peer-av").replaceChildren(avatar(active, { online: isOn, size: "sm" }));
  $("#peer-name").textContent = active;
  $("#peer-sub").textContent = c.room ? "Room" : isOn ? "online" : "offline";
  $("#text").placeholder = `Message ${active}`;
}

function openConv(name) {
  closeSheet();
  closeProfile();
  closeMenu();
  closeMsgSearch();
  const c = conv(name);
  active = name;
  c.unread = 0;
  $("#empty").hidden = true;
  $("#conv").hidden = false;
  $(".shell").classList.add("in-chat");
  renderHeader();
  renderLog();
  renderList();
  updateComposerHeight();
  save();
  if (!convPushed) {              // so the phone's back button returns to the list
    history.pushState({ conv: true }, "");
    convPushed = true;
  }
  if (!touchDevice) $("#text").focus();
}

function closeConvView() {
  active = null;
  closeSheet(); closeProfile(); closeMenu(); closeMsgSearch();
  $("#conv").hidden = true;
  $("#empty").hidden = false;
  $(".shell").classList.remove("in-chat");
  renderList();
}

// ---------- sending, joining ----------

/** handler(to, text): `to` is the open conversation. */
export function onSend(handler) {
  const form = $("#send-form");
  const box = $("#text");
  const submit = () => {
    if (!active || !box.value.trim()) return;
    handler(active, box.value);            // exactly as typed: nothing is trimmed or changed
    box.value = "";
    updateComposerHeight();
    box.focus();                           // keeps the phone keyboard open for the next message
  };
  form.addEventListener("submit", (event) => { event.preventDefault(); submit(); });
  box.addEventListener("input", updateComposerHeight);
  box.addEventListener("keydown", (event) => {
    // laptop: Enter sends, Shift+Enter adds a line. Phone: Enter adds a line, the button sends.
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing && !touchDevice) {
      event.preventDefault();
      submit();
    }
  });
}

function updateComposerHeight() {
  const box = $("#text");
  box.style.height = "auto";
  box.style.height = `${Math.min(box.scrollHeight + 2, 140)}px`;
}

/** handler(roomName)  e.g. "#general" */
export function onJoin(handler) {
  const form = $("#join-form");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const input = form.elements.namedItem("room");
    let room = input.value.trim();
    if (!room) return;
    if (!room.startsWith("#")) room = `#${room}`;
    const error = $("#join-error");
    if (!ROOM_RE.test(room)) {
      error.textContent = "Room names use letters, numbers, _ and - (up to 24 characters).";
      error.hidden = false;
      return;
    }
    error.hidden = true;
    input.value = "";
    if (rooms.includes(room)) { openConv(room); return; }
    pendingRoom = room;                    // opened as soon as the server lists it in WELCOME
    closeSheet();
    handler(room);
    toast(`Joining ${room}…`);
  });
}

function openSheet() {
  closeMenu();
  $("#join-error").hidden = true;
  const people = online.filter((u) => u !== me);
  $("#sheet-users").replaceChildren(...(people.length
    ? people.map((u) => el("button", { class: "row", type: "button", onclick: () => openConv(u) },
        avatar(u, { online: true }),
        el("div", { class: "row-main" }, el("div", { class: "row-name" }, el("span", { text: u })), el("div", { class: "row-prev", text: "Online" }))))
    : [el("p", { class: "strip-empty", text: "No one else is online" })]));
  $("#sheet").hidden = false;
  $("#join-form").elements.namedItem("room").focus();
}
function closeSheet() { $("#sheet").hidden = true; }

// ---------- search ----------

function openMsgSearch() { $("#msg-search").hidden = false; $("#msg-search-input").focus(); }
function closeMsgSearch() {
  $("#msg-search").hidden = true;
  $("#msg-search-input").value = "";
  if (active) applyMsgSearch();
}
function toggleListSearch(open) {
  $("#list-search").hidden = !open;
  if (open) $("#list-search-input").focus();
  else { $("#list-search-input").value = ""; query = ""; renderList(); }
}

// ---------- profile, room info, settings ----------

function closeMenu() { $("#menu").hidden = true; }

function closeProfile() {
  $("#profile").hidden = true;
  if (!active) $(".shell").classList.remove("in-chat");
}

/** TODO(M1/M4): the protocol has no member list yet. Until WELCOME or a new frame carries
 *  it, we show the people who wrote in the room (plus us). Replace only this function. */
function roomMembers(room) {
  const names = new Set([me]);
  for (const m of conv(room).msgs) names.add(m.from);
  return [...names];
}

function action(icon, label, onclick) {
  return el("button", { class: "act", type: "button", onclick }, el("span", { class: "circ" }, ic(icon)), label);
}

function infoRow(icon, label, value) {
  return el("div", { class: "p-row" }, ic(icon), el("div", {}, el("small", { text: label }), value));
}

function radioRow(group, value, label, hint) {
  return el("label", { class: "p-row" },
    el("input", { type: "radio", name: group, value, checked: settings[group] === value,
      onchange: () => { settings[group] = value; applySettings(); } }),
    el("span", {}, label, hint && el("small", { text: hint })));
}

function peerProfile(kind, name) {
  const c = conv(name);
  const isOn = online.includes(name);
  const members = kind === "room" ? roomMembers(name) : [];
  const nodes = [
    el("div", { class: "p-head" },
      avatar(name, { online: kind === "user" && isOn, size: "lg" }),
      el("h2", { text: name }),
      kind === "room"
        ? el("p", { class: "p-sub", text: `Room · ${members.length} ${members.length === 1 ? "person" : "people"}` })
        : el("p", { class: `p-sub${isOn ? " ok" : ""}`, text: isOn ? "online" : "offline" })),
    el("div", { class: "p-actions" },
      action("chat", "Message", () => { closeProfile(); $("#text").focus(); }),
      action("search", "Search", () => { closeProfile(); openMsgSearch(); }),
      action(c.muted ? "bell" : "bell-off", c.muted ? "Unmute" : "Mute", () => {
        c.muted = !c.muted;
        save();
        renderList();
        openProfile(kind, name);
      })),
  ];
  if (kind === "user") nodes.push(infoRow("user", "Username", el("b", { text: name })));
  nodes.push(infoRow("chat", "Messages in this chat", el("b", { text: String(c.msgs.length) })));
  if (kind === "room") {
    nodes.push(el("p", { class: "sect", text: "Members (people who wrote here)" }),
      ...members.map((u) => el("button", { class: "p-row", type: "button", onclick: () => { if (u !== me) openConv(u); } },
        avatar(u, { online: u === me || online.includes(u), size: "sm" }),
        el("span", { text: u === me ? `${u} (you)` : u }))));
  }
  const clear = el("button", { class: "p-row danger", type: "button" }, ic("trash"), el("span", { text: "Clear chat on this device" }));
  let armed = false;
  clear.addEventListener("click", () => {          // two taps, so it is never done by accident
    if (!armed) {
      armed = true;
      clear.lastChild.textContent = "Tap again to clear";
      setTimeout(() => { armed = false; clear.lastChild.textContent = "Clear chat on this device"; }, 4000);
      return;
    }
    for (const m of c.msgs) byId.delete(m.id);
    c.msgs = [];
    c.unread = 0;
    renderLog(); renderList(); save();
    closeProfile();
    toast("Chat cleared on this device");
  });
  nodes.push(clear);
  return nodes;
}

function meProfile() {
  return [
    el("div", { class: "p-head" }, avatar(me, { size: "lg" }), el("h2", { text: me }),
      el("p", { class: `p-sub${net.state === "online" ? " ok" : ""}`, text: $("#status").textContent })),
    infoRow("user", "Username", el("b", { text: me })),
    infoRow("send", "Protocol", el("b", { text: PROTO_NAME[net.proto] ?? "unknown" })),
    el("p", { class: "sect", text: "Theme" }),
    radioRow("theme", "system", "Same as the device"),
    radioRow("theme", "light", "Light"),
    radioRow("theme", "dark", "Dark"),
    el("p", { class: "sect", text: "Chat list" }),
    radioRow("layout", "modern", "Tabs and online strip", "People and rooms in separate tabs"),
    radioRow("layout", "classic", "Classic", "One list with Rooms and People sections"),
    el("p", { class: "sect", text: "Avatars beside messages" }),
    radioRow("avatars", "all", "All chats"),
    radioRow("avatars", "rooms", "Rooms only", "Like WhatsApp: one-to-one chats have no avatars"),
    el("button", { class: "p-row danger", type: "button", onclick: () => location.reload() }, ic("logout"), el("span", { text: "Log out" })),
  ];
}

function openProfile(kind, name) {
  closeMenu();
  $("#profile-title").textContent = kind === "me" ? "Profile and settings" : kind === "room" ? "Room info" : "Profile";
  $("#profile-body").replaceChildren(...(kind === "me" ? meProfile() : peerProfile(kind, name)));
  $("#profile").hidden = false;
  $(".shell").classList.add("in-chat");   // on a phone the chat pane (with the profile) slides in
}

// ---------- login extras: show/hide password, host-only server status ----------

function initPassword() {
  const field = $("#login-form").elements.namedItem("password");
  const button = $("#pw-toggle");
  button.addEventListener("click", () => {
    const show = field.type === "password";
    field.type = show ? "text" : "password";
    button.setAttribute("aria-pressed", String(show));
    button.setAttribute("aria-label", show ? "Hide password" : "Show password");
    button.replaceChildren(ic(show ? "eye-off" : "eye"));
    field.focus();
  });
}

/** The laptop that runs the server opens the page as localhost; phones use its Wi-Fi address. */
const isHost = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);

/** A small "Server status" pill on the login page. Only the host gets it: for other devices
 *  it is never created. (It hides a link; it is not a lock: /stats is still open to anyone
 *  who types the address. Blocking that needs a check in the server code.) */
function mountHostBadge() {
  const label = el("span", { text: "Server status" });
  const badge = el("a", { class: "host-badge", href: "/stats", target: "_blank", rel: "noopener", title: "Open the live server dashboard" },
    el("span", { class: "hb-dot" }), label);
  $("#login-view").append(badge);
  const poll = async () => {
    if ($("#login-view").hidden) return;
    try {
      const response = await fetch("/api/stats", { cache: "no-store" });
      if (!response.ok) throw new Error(response.status);
      const stats = await response.json();
      badge.classList.remove("bad");
      label.textContent = `Server running · ${stats.active_connections ?? 0} connected`;
    } catch {
      badge.classList.add("bad");
      label.textContent = "Server not reachable";
    }
  };
  poll();
  setInterval(poll, 3000);
}

// ---------- resizable chat list (laptops), like WhatsApp Web ----------

function initResizer() {
  const handle = $("#resizer");
  const shell = $(".shell");
  const root = document.documentElement;
  const KEY = "er8y:list-width";
  const MIN = 280, MAX = 560;
  const setWidth = (px, persist = true) => {
    const width = Math.round(Math.max(MIN, Math.min(px, MAX, window.innerWidth * 0.55)));
    root.style.setProperty("--list-w", `${width}px`);
    handle.setAttribute("aria-valuenow", String(width));
    if (persist) write(KEY, width);
    return width;
  };
  const saved = read(KEY);
  if (Number(saved) > 0) root.style.setProperty("--list-w", `${saved}px`);

  handle.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    handle.setPointerCapture(event.pointerId);
    document.body.classList.add("resizing");
  });
  handle.addEventListener("pointermove", (event) => {
    if (handle.hasPointerCapture(event.pointerId)) setWidth(event.clientX - shell.getBoundingClientRect().left);
  });
  const stop = () => document.body.classList.remove("resizing");
  handle.addEventListener("pointerup", stop);
  handle.addEventListener("pointercancel", stop);
  handle.addEventListener("dblclick", () => {          // back to the default width
    root.style.removeProperty("--list-w");
    write(KEY, null);
  });
  handle.addEventListener("keydown", (event) => {
    const now = $(".list-pane").getBoundingClientRect().width;
    if (event.key === "ArrowLeft") setWidth(now - 20);
    else if (event.key === "ArrowRight") setWidth(now + 20);
    else if (event.key === "Home") { root.style.removeProperty("--list-w"); write(KEY, null); }
    else return;
    event.preventDefault();
  });
}

// ---------- wiring (runs once, when this module loads) ----------

function init() {
  for (const button of document.querySelectorAll(".tab")) {
    button.addEventListener("click", () => { tab = button.dataset.tab; renderList(); });
  }
  $("#fab").addEventListener("click", openSheet);
  $("#sheet-close").addEventListener("click", closeSheet);
  $("#sheet").addEventListener("click", (event) => { if (event.target.id === "sheet") closeSheet(); });
  $("#btn-list-search").addEventListener("click", () => toggleListSearch($("#list-search").hidden));
  $("#list-search-close").addEventListener("click", () => toggleListSearch(false));
  $("#list-search-input").addEventListener("input", (event) => { query = event.target.value; renderList(); });
  $("#btn-menu").addEventListener("click", (event) => { event.stopPropagation(); $("#menu").hidden = !$("#menu").hidden; });
  $("#menu").addEventListener("click", (event) => {
    const act = event.target.closest("button")?.dataset.act;
    if (act === "profile") openProfile("me");
    if (act === "logout") location.reload();     // closes the socket; the cached chats stay on the device
  });
  document.addEventListener("click", (event) => { if (!event.target.closest("#menu, #btn-menu")) closeMenu(); });

  $("#btn-back").addEventListener("click", () => { if (convPushed) history.back(); else closeConvView(); });
  $("#peer").addEventListener("click", () => { if (active) openProfile(conv(active).room ? "room" : "user", active); });
  $("#profile-back").addEventListener("click", closeProfile);
  $("#btn-msg-search").addEventListener("click", () => ($("#msg-search").hidden ? openMsgSearch() : closeMsgSearch()));
  $("#msg-search-close").addEventListener("click", closeMsgSearch);
  $("#msg-search-input").addEventListener("input", applyMsgSearch);

  window.addEventListener("popstate", () => {
    if (convPushed) { convPushed = false; closeConvView(); }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (!$("#sheet").hidden) closeSheet();
    else if (!$("#profile").hidden) closeProfile();
    else if (!$("#menu").hidden) closeMenu();
    else if (!$("#msg-search").hidden) closeMsgSearch();
  });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && active && convs.get(active)?.unread) {
      convs.get(active).unread = 0;
      save();
      renderList();
    }
  });
  if (window.visualViewport) {       // keeps the composer above the phone keyboard (iPhone)
    const sync = () => {
      if (visualViewport.scale === 1) document.documentElement.style.setProperty("--vh", `${visualViewport.height}px`);
    };
    visualViewport.addEventListener("resize", sync);
    sync();
  }
  initPassword();
  initResizer();
  if (isHost) mountHostBadge();
  applySettings();
}

init();
