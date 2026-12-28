// The web player: the channel being heard, the channels to choose from, and what was
// played. What comes next is a surprise.

import { active, button, channels, current, elapsed, here, played, problem, start } from "./channels.js";
import { $, cover, duration, el, get, icon, showAccount } from "./common.js";
import * as player from "./player.js";

const PLAYED = 10;
const shown = {}; // what each part of the page shows, to draw only what has changed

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
    track ? cover(track.album, 320) : icon(channel),
    el("div", { class: "text" },
      el("span", { class: "name" }, icon(channel), channel.name),
      el("span", { class: "title" }, track?.title ?? "Nothing to play"),
      el("span", { class: "sub" }, track?.artist.join(", ") ?? "")),
    button(channel));
  // Only the button stops, so a click on the channel being heard does no harm.
  node.addEventListener("click", (e) => {
    if (!e.target.closest("button") && !active(channel.id)) player.play(channel);
  });
  return node;
}

function draw() {
  const { on, channel } = player.state;
  document.body.classList.toggle("listening", Boolean(channel));
  $("#silent").textContent = problem || "There is no channel yet.";
  $("#silent").hidden = !problem && channels.length > 0;
  const seen = channels.map((c) => [c.id, c.name, c.icon, current(c)]);
  part("channels", [seen, on, channel?.id], () => $("#channels").replaceChildren(...channels.map(card)));
  $("#stage").hidden = !channel;
  if (channel) stage(channel, on);
  else document.title = "cortege";
}

/** The channel that was chosen. */
function stage(channel, on) {
  const track = current(channel);
  document.title = on && track ? `${track.title} · cortege` : "cortege";
  part("channel", [channel.id, channel.name, channel.icon], () => $("#playing-channel").replaceChildren(icon(channel), channel.name));
  part("track", [channel.id, track], () => {
    $("#playing-cover").replaceChildren(track ? cover(track.album, 800) : icon(channel));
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
  $("#played").hidden = !before.length;
  part("played", before, () => $("#played ol").replaceChildren(...before.map(past)));
}

function past(play) {
  const start = here(play.start).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  return el("li", {}, el("span", { class: "time" }, start), cover(play.album, 96),
    el("span", { class: "text" }, play.title,
      el("span", { class: "sub" }, `${play.artist.join(", ")} · ${play.album.title}`)));
}

$("#toggle").addEventListener("click", () => player.toggle(player.state.channel));
get("/api/me").then(showAccount, () => {});
start(draw);
