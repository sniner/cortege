// The page for one's own account.

import { $, date, el, get, request, send } from "../common.js";
import * as tokens from "./tokens.js";

const form = $("#password");

function say(text, good) {
  const line = $("#answer");
  line.textContent = text;
  line.className = good ? "good" : "problem";
  line.hidden = !text;
}

async function sessions() {
  const found = await get("/api/account/sessions");
  $("#sessions").replaceChildren(...found.map(device));
}

function device(session) {
  const end = session.current ? null : el("button", { type: "button", "aria-label": `Sign out ${session.device}` }, "Sign out");
  end?.addEventListener("click", async () => {
    end.disabled = true;
    await request(`/api/account/sessions/${session.id}`, { method: "DELETE" });
    sessions();
  });
  return el("li", {}, el("span", { class: "text" }, session.device,
    el("span", { class: "sub" }, session.current ? "This device" : `Last used ${date(session.used)}`)), end);
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (form.new.value !== form.again.value) return say("The two new passwords differ.");
  say("");
  try {
    await send("PUT", "/api/account/password", { current: form.current.value, new: form.new.value });
    form.reset();
    say("The password has been changed.", true);
    sessions();
  } catch (error) {
    say(`Not changed: ${error.message}.`);
  }
});

$("#logout").addEventListener("click", async () => {
  await request("/api/logout", { method: "POST" });
  location.replace("/");
});

await sessions(); // leads to the login if necessary
const { me } = await get("/api/me");
await tokens.start(me);
$("#name").textContent = me.name;
$("#role").textContent = {
  listen: "This account can listen.",
  edit: "This account can listen and use the studio.",
  admin: "This account can listen, use the studio and manage accounts.",
}[me.role];
$("#studio").hidden = me.role === "listen";
$("main").hidden = false;
if (location.hash) $(location.hash)?.scrollIntoView();
