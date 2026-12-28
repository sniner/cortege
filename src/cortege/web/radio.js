// The web player: the channels and what they play now. What comes next is a surprise.

import { active, button, channels, current, problem, start } from "./bar.js";
import { $, cover, el, icon } from "./common.js";
import * as player from "./player.js";

let shown = ""; // what the page shows, to draw only what has changed

function card(channel) {
  const track = current(channel);
  return el("div", { class: "channel" + (active(channel.id) ? " on" : "") },
    track ? cover(track.album, 320) : icon(channel),
    el("div", { class: "text" },
      el("span", { class: "name" }, icon(channel), channel.name),
      el("span", { class: "title" }, track?.title ?? "Nothing to play"),
      el("span", { class: "sub" }, track?.artist.join(", ") ?? "")),
    button(channel));
}

function draw() {
  const { on, channel } = player.state;
  const tracks = channels.map(current);
  const heard = on && current(channel);
  document.title = heard ? `${heard.title} · cortege` : "cortege";
  $("#silent").textContent = problem || "There is no channel yet.";
  $("#silent").hidden = !problem && channels.length > 0;
  const state = JSON.stringify([channels.map((c) => [c.id, c.name, c.icon]), tracks, on, channel?.id]);
  if (state === shown) return;
  shown = state;
  $("#channels").replaceChildren(...channels.map(card));
}

start({ drawn: draw });
