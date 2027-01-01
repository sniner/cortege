// What the settings show of the library: how much is in it, and how reading it goes.

import { $, count, el, get, send, toast, user } from "./common.js";
import { reload } from "./library.js";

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
    updating(library);
    measuring(library.measuring);
    if (library.measuring.running) wait = 5000;
    if (scan.running) wait = 1000;
    // Albums came in or changed while the page was open.
    if (before?.running && (!scan.running || before.step !== scan.step)) reload();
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
  if (scan.updated && !scan.running) line.append(scan.error ? `. Entered in the album.toml files: ${written(scan.updated)}.` : ` · ${written(scan.updated)}`);
  const lines = [
    ...scan.undescribed.map((f) => `${f}: not in the library yet, it has no album.toml`),
    ...scan.problems.map((p) => `${p.where}: ${p.what}`),
  ];
  $("#problems").hidden = !lines.length;
  $("#problems summary").textContent = count(scan.problem_count + scan.undescribed.length, "note");
  $("#problems ul").replaceChildren(...lines.map((l) => el("li", {}, l)));
}

/** What an update did to the album.toml files. */
function written({ new: added, changed }) {
  const parts = [added && count(added, "new album"), changed && `${count(changed, "album")} with new or renamed files`];
  return parts.filter(Boolean).join(", ") || "no new music";
}

/** What an admin can do: bring the album.toml files up to date, and confirm that many albums
 * were removed. The others are told that an admin can. */
function updating({ albums, scan, read_only: readOnly }) {
  const manages = user.role === "admin";
  $("#update").hidden = $("#about-update").hidden = !manages;
  $("#update").disabled = scan.running || Boolean(readOnly);
  $("#about-update").textContent = readOnly
    ? `"Update library" is not available, because cortege cannot write into the library: ${readOnly}.`
    : '"Update library" is for new music and renamed files: it enters them in the album.toml files and reads the library again. Your audio files are never changed.';
  $("#missing").hidden = !scan.missing || scan.running;
  $("#missing span").textContent = manages ? "If you removed these albums yourself, confirm it:"
    : "If these albums were removed on purpose, an admin can confirm it here.";
  $("#allow-missing").hidden = !manages;
  // With a new installation, no album has an album.toml yet.
  $("#no-albums").hidden = albums > 0 || scan.running || !scan.undescribed.length;
  $("#no-albums").replaceChildren(...(manages
    ? ['Your music has to be entered first: press "Update library" in the ', el("a", { href: "#/settings" }, "settings"), "."]
    : ["The music has to be entered first. An admin can do that in the settings."]));
}

/** Only shown while it goes on: it needs hours for a large library, but only once. */
function measuring({ running, done, total }) {
  $("#measuring").hidden = !running;
  $("#measuring").textContent = `Measuring the loudness: ${done.toLocaleString("en")} of ${count(total, "track")}`;
}

for (const [button, path] of [["#rescan", "scan"], ["#update", "update"], ["#allow-missing", "scan/allow-missing"]]) {
  $(button).addEventListener("click", async () => {
    try {
      await send("POST", `/api/library/${path}`);
    } catch (e) {
      toast(`Not started: ${e.message}.`);
    }
    status();
  });
}
