// The strip above the channels: what the service itself is doing.

import { count, el, get } from "./common.js";

const MINUTE = 60;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

/** The facts, from the channels and what the service says about itself. */
export async function facts(channels) {
  const [service, library] = await Promise.all([get("/api/status"), get("/api/library")]);
  const listeners = channels.reduce((sum, c) => sum + c.listeners, 0);
  // The clocks of the two computers may differ.
  const age = service.time - service.started;
  return [
    ["Version", service.version],
    ["Running since", moment(Date.now() / 1000 - age), lasting(age)],
    ["On air", count(channels.length, "channel")],
    ["Listening now", count(listeners, "listener")],
    ["Library", count(library.tracks, "track"), doing(library)],
  ].map(([name, value, more]) => el("div", {}, el("dt", {}, name),
    el("dd", {}, value, more ? el("span", { class: "dim" }, more) : null)));
}

export const unreachable = () => el("div", { class: "alarm" }, el("dt", {}, "Service"),
  el("dd", {}, "No connection", el("span", { class: "dim" }, "trying again")));

function moment(time) {
  const date = new Date(time * 1000);
  const clock = date.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  if (date.toDateString() === new Date().toDateString()) return clock;
  return `${date.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}, ${clock}`;
}

function lasting(seconds) {
  if (seconds < HOUR) return `${Math.floor(seconds / MINUTE)} min`;
  const [days, hours] = [Math.floor(seconds / DAY), Math.floor(seconds / HOUR) % 24];
  return days ? `${count(days, "day")} ${hours} h` : `${hours} h ${Math.floor(seconds / MINUTE) % 60} min`;
}

function doing({ scan, measuring }) {
  if (scan.running) return "being read";
  if (scan.error) return "could not be read";
  if (measuring.running) return `measuring the loudness, ${Math.floor((100 * measuring.done) / measuring.total)}%`;
  if (scan.problem_count) return count(scan.problem_count, "problem");
  return scan.finished ? `read ${moment(Date.parse(scan.finished) / 1000)}` : null;
}
