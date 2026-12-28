// The page to sign in. It leads back to the page that needed it.

import { $, get, reason } from "../common.js";

const form = $("#login");

/** Only pages of this service: the address may come from a link on another one. */
function next() {
  const wanted = new URL(new URLSearchParams(location.search).get("next") ?? "/", location.origin);
  return wanted.origin === location.origin ? wanted.href : "/";
}

function say(problem) {
  $("#problem").textContent = problem;
  $("#problem").hidden = !problem;
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const button = form.querySelector("button");
  button.disabled = true;
  say("");
  try {
    const response = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: form.name.value, password: form.password.value }),
    });
    if (response.ok) return void location.replace(next());
    const text = reason(await response.json().catch(() => ({}))) ?? `error ${response.status}`;
    say(`${text[0].toUpperCase()}${text.slice(1)}.`);
    form.password.select();
  } catch {
    say("The service does not answer.");
  }
  button.disabled = false;
});

const { me, empty } = await get("/api/me");
if (me) location.replace(next());
form.hidden = empty;
$("#empty").hidden = !empty;
// Only answered if a channel is open to everyone.
const channels = await fetch("/api/channels").catch(() => null);
$("#open").hidden = !channels?.ok;
