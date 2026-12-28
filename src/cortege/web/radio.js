// The web player. It has two views: the channels to choose from, with a bar for the one
// being heard, and the large view of that channel with what was played before. What comes
// next is a surprise.

import { active, button, channels, current, elapsed, here, played, problem, start } from "./channels.js";
import { $, cover, duration, el, get, icon, showAccount } from "./common.js";
import * as player from "./player.js";

const PLAYED = 10;
const wide = matchMedia("(min-width: 800px) and (min-height: 500px)"); // as in style.css; the channels have large covers
const shown = {}; // what each part of the page shows, to draw only what has changed

/** Whether the large view is shown. It is an entry in the history of the browser, so the
 * back button and the gesture of a phone lead to the channels. */
const large = () => Boolean(history.state?.large && player.state.channel);
let scrolled = 0; // where the list of the channels was left

function open(click) {
  if (large()) return;
  scrolled = scrollY;
  history.pushState({ large: true }, "");
  turn(click.detail === 0);
}

/** Show the view the history asks for. The focus only follows those who use the keyboard,
 * for others the browser would draw a frame around it. */
function turn(keyboard) {
  draw();
  scrollTo(0, large() ? 0 : scrolled);
  if (keyboard) (large() ? $("#back") : $("#open")).focus({ preventScroll: true });
}

/** Draw a part of the page if its data are not those it was drawn for. */
function part(name, data, make) {
  const state = JSON.stringify(data);
  if (state === shown[name]) return;
  shown[name] = state;
  make();
}

function card(channel) {
  const track = current(channel);
  const chosen = player.state.channel?.id === channel.id;
  const node = el("div", { class: chosen ? "channel on" : "channel" },
    track ? cover(track.album, wide.matches ? 800 : 320) : icon(channel),
    el("div", { class: "text" },
      el("span", { class: "name" }, icon(channel), channel.name),
      el("span", { class: "title" }, track?.title ?? "Nothing to play"),
      el("span", { class: "sub" }, track?.artist.join(", ") ?? "")),
    button(channel));
  // Only the button stops. It has done its work when the click arrives here.
  node.addEventListener("click", (e) => {
    if (!e.target.closest("button") && !active(channel.id)) player.play(channel);
    if (active(channel.id)) open(e);
  });
  return node;
}

function draw() {
  const { on, channel } = player.state;
  $("#silent").textContent = problem || "There is no channel yet.";
  $("#silent").hidden = !problem && channels.length > 0;
  const seen = channels.map((c) => [c.id, c.name, c.icon, current(c)]);
  part("channels", [seen, on, channel?.id, wide.matches], () => $("#channels").replaceChildren(...channels.map(card)));
  document.body.classList.toggle("large", large());
  $("#channels").hidden = large();
  $(".brand").hidden = large();
  $("#back").hidden = $("#stage").hidden = !large();
  $("#player").hidden = !channel || large();
  if (channel) {
    stage(channel, on);
    small(channel, on);
  }
  else document.title = "cortege";
}

/** The channel that was chosen. */
function stage(channel, on) {
  const track = current(channel);
  document.title = on && track ? `${track.title} · cortege` : "cortege";
  part("channel", [channel.id, channel.name, channel.icon], () => $("#playing-channel").replaceChildren(icon(channel), channel.name));
  part("track", [channel.id, track], () => {
    $("#playing-cover").replaceChildren(track ? cover(track.album, 800) : icon(channel));
    $("#backdrop").replaceChildren(...(track ? [cover(track.album, 96)] : []));
    $("#playing-title").textContent = track?.title ?? "Nothing to play";
    $("#playing-artist").textContent = track?.artist.join(", ") ?? "";
    $("#playing-album").textContent = track ? [track.album.title, track.album.year].filter(Boolean).join(" · ") : "";
    if (track) player.announce(track);
  });
  const time = track && on ? elapsed(channel, track) : 0;
  $("#progress").hidden = !track;
  $("#progress").value = track ? time / track.duration : 0;
  $("#playing-state").textContent = player.state.problem
    || (!on ? "Paused" : track ? `${duration(time)} of ${duration(track.duration)}` : "");
  $("#toggle").textContent = on ? "❚❚" : "▶\ufe0e";
  $("#toggle").setAttribute("aria-label", on ? "Pause" : "Play");
  const before = played(channel).slice(0, PLAYED);
  $("#played").hidden = !large() || !before.length;
  part("played", before, () => $("#played ol").replaceChildren(...before.map(past)));
}

/** The bar below the channels. */
function small(channel, on) {
  const track = current(channel);
  const { problem } = player.state;
  part("small", [channel.id, channel.name, channel.icon, track, on, problem], () => {
    $("#small-cover").replaceChildren(track ? cover(track.album, 96) : icon(channel));
    $("#small-title").textContent = track?.title ?? "Nothing to play";
    $("#small-state").textContent = problem || [channel.name, track?.artist.join(", ")].filter(Boolean).join(" · ");
    $("#small-toggle").replaceChildren(button(channel));
  });
}

function past(play) {
  const start = here(play.start).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  return el("li", {}, el("span", { class: "time" }, start), cover(play.album, 96),
    el("span", { class: "text" }, play.title,
      el("span", { class: "sub" }, `${play.artist.join(", ")} · ${play.album.title}`)));
}

// After a reload nothing is being heard, so there is nothing to show large.
history.replaceState(null, "");
history.scrollRestoration = "manual";
addEventListener("popstate", () => turn(document.activeElement === $("#back")));
$("#open").addEventListener("click", open);
$("#back").addEventListener("click", () => history.back());
$("#toggle").addEventListener("click", () => player.toggle(player.state.channel));
// Only with HTTPS, and needed for an installed player that has no connection.
navigator.serviceWorker?.register("/sw.js").catch(() => {});
get("/api/me").then(showAccount, () => {});
start(draw);
