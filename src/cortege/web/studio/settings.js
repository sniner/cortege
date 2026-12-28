// The settings: the accounts. The part about the library is in library.js.

import { $, date, deleting, el, get, send, toast, user } from "./common.js";

const form = $("#new-account");

export async function show() {
  document.title = "Settings · cortege";
  const manages = user.role === "admin";
  $("#manage-accounts").hidden = !manages;
  if (!manages) return;
  try {
    $("#accounts").replaceChildren(...(await get("/api/accounts")).map(card));
  } catch (e) {
    toast(`The accounts could not be loaded (${e.message}).`);
  }
}

/** Return whether it worked. */
async function attempt(action) {
  let done = true;
  try {
    await action();
  } catch (e) {
    toast(`Not changed: ${e.message}.`);
    done = false;
  }
  await show();
  return done;
}

function card(account) {
  const { id, name, own, locked } = account;
  const change = (values) => attempt(() => send("PATCH", `/api/accounts/${id}`, values));
  const state = locked ? "Locked" : account.used ? `Last used ${date(account.used)}` : "Not used yet";
  const text = el("span", { class: "text" }, el("span", { class: "name" }, name), el("span", { class: "sub" }, own ? "Your account" : state));
  if (own) {
    return el("li", {}, text, el("span", { class: "dim" }, "Admin"), el("a", { href: "/account/" }, "Password, devices and tokens"));
  }
  const role = el("select", { "aria-label": `What ${name} can do` }, new Option("Can listen", "listen"), new Option("Can edit", "edit"), new Option("Admin", "admin"));
  role.value = account.role;
  role.addEventListener("change", () => change({ role: role.value }));
  const lock = el("button", { type: "button", "aria-label": `${locked ? "Unlock" : "Lock"} ${name}`,
    title: locked ? null : "Sign out everywhere, stop the players with a token, and refuse the password until it is unlocked" },
  locked ? "Unlock" : "Lock");
  lock.addEventListener("click", () => change({ locked: !locked }));
  const [button, field] = password(name, change);
  return el("li", { class: locked ? "locked" : null }, text, role, button, lock,
    deleting(name, () => attempt(() => send("DELETE", `/api/accounts/${id}`))), field);
}

/** The button for a new password and the field that it shows. */
function password(name, change) {
  const input = el("input", { type: "password", placeholder: "New password, at least 8 characters", "aria-label": `New password for ${name}`,
    minlength: 8, maxlength: 1000, autocomplete: "new-password", required: "" });
  const field = el("form", { hidden: "" }, input, el("button", { type: "submit" }, "Set"));
  field.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (await change({ password: input.value })) toast(`${name} has a new password and is signed out everywhere.`);
  });
  const button = el("button", { type: "button", "aria-expanded": "false" }, "New password…");
  button.addEventListener("click", () => {
    field.hidden = !field.hidden;
    button.setAttribute("aria-expanded", String(!field.hidden));
    if (!field.hidden) input.focus();
  });
  return [button, field];
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const values = { name: form.name.value, password: form.password.value, role: form.role.value };
  if (await attempt(() => send("POST", "/api/accounts", values))) form.reset();
});
