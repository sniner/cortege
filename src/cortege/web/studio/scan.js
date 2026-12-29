// What the settings show of the library: how much is in it, and how reading it goes.

import { $, count, el, get, request } from "./common.js";
import { refresh } from "./library.js";

let before = null; // the scan as last seen

export async function status() {
  let wait = 60_000;
  try {
    const library = await get("/api/library");
    const hours = Math.round(library.duration / 3600);
    $("#totals").textContent = [count(library.albums, "album"), count(library.artists, "artist"),
      count(library.tracks, "track"), count(hours, "hour")].join(" · ");
    const scan = library.scan;
    report(scan);
    if (scan.running) wait = 1000;
    // Albums came in or changed while the page was open.
    if (before?.running && (!scan.running || before.step !== scan.step)) refresh();
    before = scan;
  } catch (e) {
    $("#scan").textContent = "The service does not answer.";
    wait = 5000;
  }
  clearTimeout(status.timer);
  status.timer = setTimeout(status, wait);
}

function report(scan) {
  const line = $("#scan");
  line.classList.toggle("bad", Boolean(scan.error));
  $("#rescan").disabled = scan.running;
  if (scan.running) {
    const of = scan.total ? ` of ${scan.total.toLocaleString("en")}` : "";
    const share = scan.total || scan.done ? `: ${scan.done.toLocaleString("en")}${of}` : "";
    line.textContent = `${scan.step}${share}`;
  } else if (scan.error) {
    line.textContent = scan.error;
  } else {
    line.textContent = scan.finished
      ? `Last read ${new Date(scan.finished).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}` : "";
  }
  const lines = [
    ...scan.undescribed.map((f) => `${f}: no album.toml yet, run cortege describe`),
    ...scan.problems.map((p) => `${p.where}: ${p.what}`),
  ];
  $("#problems").hidden = !lines.length;
  $("#problems summary").textContent = count(scan.problem_count + scan.undescribed.length, "note");
  $("#problems ul").replaceChildren(...lines.map((l) => el("li", {}, l)));
}

$("#rescan").addEventListener("click", async () => {
  await request("/api/library/scan", { method: "POST" });
  status();
});
