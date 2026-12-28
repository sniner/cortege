// The tokens of the account, and the addresses that have them.

import { $, date, deleting, el, get, send } from "../common.js";

const EYE = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M1.5 10S4.5 4.5 10 4.5 18.5 10 18.5 10 15.5 15.5 10 15.5 1.5 10 1.5 10Z"/><circle cx="10" cy="10" r="2.5"/><path class="slash" d="M3.5 16.5l13-13"/></svg>';
const shown = new Set(); // ids of the tokens that can be seen
const made = new Map(); // the secrets of tokens for editing that were made just now, by id
let channels = [];

export async function start(me) {
  $("#editing").hidden = $("#tokens select").hidden = me.role === "listen";
  await show();
}

async function show() {
  const [found, onAir] = await Promise.all([get("/api/account/tokens"), get("/api/channels")]);
  channels = onAir;
  $("#tokens ul").replaceChildren(...found.map(row));
}

const state = (token) => (token.used ? `Last used ${date(token.used)}` : `Created ${date(token.created)}, not used yet`);

function row(token) {
  if (token.role === "edit") return editing(token);
  const eye = el("button", { type: "button", class: "eye", title: "Show the token and its addresses", "aria-label": `Show ${token.name}` });
  eye.innerHTML = EYE;
  const secret = el("div", { class: "secret" }, el("code", {}, token.secret), addresses(token));
  const draw = () => {
    secret.hidden = !shown.has(token.id);
    eye.setAttribute("aria-expanded", String(!secret.hidden));
  };
  eye.addEventListener("click", () => {
    if (!shown.delete(token.id)) shown.add(token.id);
    draw();
  });
  draw();
  return el("li", {}, el("span", { class: "text" }, token.name, el("span", { class: "sub" }, `Can listen · ${state(token)}`)), eye,
    remove(token), secret);
}

/** A token for editing is shown only once: the service itself does not know it any more. */
function editing(token) {
  const secret = made.get(token.id);
  return el("li", {}, el("span", { class: "text" }, token.name, el("span", { class: "sub" }, `Can edit · ${state(token)}`)),
    secret ? copying("Copy token", `the token ${token.name}`, secret) : null, remove(token),
    secret ? el("div", { class: "secret" }, el("code", {}, secret), el("span", { class: "problem" }, "Copy it now, it will not be shown again.")) : null);
}

const remove = (token) => deleting(token.name, () => attempt(() => send("DELETE", `/api/account/tokens/${token.id}`)));

function addresses(token) {
  if (!channels.length) return el("p", { class: "dim" }, "There is no channel at the moment.");
  const address = (path) => `${location.origin}${path}?token=${token.secret}`;
  return el("div", { class: "copy" }, ...channels.flatMap((c) => [
    el("span", {}, c.name),
    copying("Copy MP3", `the MP3 address of ${c.name}`, address(c.mp3)),
    copying("Copy HLS", `the HLS address of ${c.name}`, address(c.hls)),
  ]));
}

function copying(label, what, text) {
  const button = el("button", { type: "button", "aria-label": `Copy ${what}` }, label);
  button.addEventListener("click", async () => {
    button.textContent = await copy(text) ? "Copied" : "Not copied";
    setTimeout(() => (button.textContent = label), 2000);
  });
  return button;
}

async function copy(text) {
  // Without HTTPS browsers only have the old way.
  if (navigator.clipboard) return navigator.clipboard.writeText(text).then(() => true, () => false);
  const field = el("textarea", { readonly: "" });
  Object.assign(field.style, { position: "fixed", opacity: 0 });
  field.value = text;
  document.body.append(field);
  field.select();
  const done = document.execCommand("copy");
  field.remove();
  return done;
}

async function attempt(action) {
  const line = $("#token-problem");
  line.hidden = true;
  try {
    await action();
  } catch (e) {
    line.textContent = `${e.message[0].toUpperCase()}${e.message.slice(1)}.`;
    line.hidden = false;
  }
  await show();
}

$("#tokens form").addEventListener("submit", (e) => {
  e.preventDefault();
  const form = e.target;
  attempt(async () => {
    const token = await send("POST", "/api/account/tokens", { name: form.name.value, role: form.role.value });
    // It is needed now.
    if (token.role === "edit") made.set(token.id, token.secret);
    else shown.add(token.id);
    form.reset();
  });
});
