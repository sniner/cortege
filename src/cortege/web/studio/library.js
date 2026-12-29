// The media library: a list of albums with search and filters, and a page per album.
// What is shown is in the address after the "#", so links and the back button work.

import { tools } from "./add-button.js";
import { $, count, cover, duration, el, get, request } from "./common.js";
import { desk } from "./editor/desk.js";
import { Track, find, remember, tracksOf } from "./items.js";

const PAGE = 100;
const NAMES = 3; // of playlists that are shown for a track, the others after a click
const form = $("#filter");

function address(values) {
  const query = new URLSearchParams(Object.entries(values).filter(([, v]) => v));
  return query.size ? `#/library?${query}` : "#/library";
}

// The list

let shown = null; // the address the list was filled for
let load = null; // the running or finished loading of the list
let scrolled = 0;

let left = "#/library";
/** The address of the list as it was last seen. */
export const last = () => left;

class Loading {
  constructor(values) {
    this.values = values;
    this.offset = 0;
    this.total = Infinity;
    this.busy = false;
  }

  get current() { return load === this; }

  async next() {
    if (this.busy || this.offset >= this.total) return;
    this.busy = true;
    try {
      const { q, genre, artist, years, sort } = this.values;
      const [from, to] = range(years);
      const query = new URLSearchParams({ offset: this.offset, limit: PAGE });
      for (const [k, v] of Object.entries({ q, genre, artist, from, to, sort })) if (v) query.set(k, v);
      const page = await get(`/api/albums?${query}`);
      if (!this.current) return;
      if (this.offset === 0) {
        $("#albums").replaceChildren();
        describe(page.total, this.values);
      }
      $("#albums").append(...page.items.map(item));
      this.total = page.total;
      this.offset += PAGE;
    } catch (e) {
      if (this.current) $("#result").textContent = `The albums could not be loaded (${e.message}).`;
      return;
    } finally {
      this.busy = false;
    }
    if (this.current && nearEnd()) this.next();
  }

  async tracks() {
    const { q } = this.values;
    const page = q ? await get(`/api/tracks?${new URLSearchParams({ q })}`) : { total: 0, items: [] };
    if (!this.current) return;
    $("#found").hidden = !page.total;
    const more = page.total > page.items.length ? `, the best ${page.items.length} are shown` : "";
    $("#found h2").textContent = count(page.total, "track") + more;
    $("#found ol").replaceChildren(...page.items.map(track));
  }
}

const nearEnd = () => !$("#list").hidden && $("#more").getBoundingClientRect().top < innerHeight * 2;

/** "1980s" is a decade, "1984" a year. */
function range(years) {
  if (!years) return [];
  const first = parseInt(years, 10);
  return years.endsWith("s") ? [first, first + 9] : [first, first];
}

function item(album) {
  return el("a", { class: "item", href: `#/album/${album.id}`, "data-album": album.id },
    cover(album, 320),
    el("span", { class: "title", title: album.title }, album.title),
    el("span", { class: "sub", title: album.artist.join(", ") }, album.artist.join(", ")),
    el("span", { class: "sub" }, album.year ? String(album.year) : "\u00a0"));
}

function track(t) {
  const track = new Track(t);
  const ref = remember(track);
  return el("li", { "data-ref": ref }, el("a", { href: `#/album/${t.album.id}` },
    cover(t.album, 96),
    el("span", { class: "text" }, t.title,
      el("span", { class: "sub" }, `${t.artist.join(", ")} · ${t.album.title}`)),
    el("span", { class: "time" }, duration(t.duration))), tools(track), uses(ref, t.playlists));
}

/** The playlists a track is in. A click opens one at the track. */
function uses(ref, playlists) {
  if (!playlists.length) return null;
  const names = playlists.map(({ playlist, name, times }) => {
    const again = times > 1 ? `, ${times} times in it: click again for the next one` : "";
    const button = el("button", { type: "button", title: `Show the track in ${name}${again}` },
      times > 1 ? `${name} (${times}×)` : name);
    button.onclick = () => desk.locate(playlist, ref);
    return button;
  });
  const line = el("span", { class: "sub uses" }, names.length === 1 ? "Playlist: " : "Playlists: ");
  const list = (buttons) => buttons.flatMap((button, i) => (i ? [", ", button] : [button]));
  const rest = names.splice(names.length > NAMES + 1 ? NAMES : names.length);
  line.append(...list(names));
  if (rest.length) {
    const more = el("button", { type: "button" }, `${rest.length} more`);
    more.onclick = () => more.replaceWith(...list(rest));
    line.append(", ", more);
  }
  return line;
}

function describe(total, values) {
  const line = $("#result");
  line.replaceChildren(total ? count(total, "album") : "No albums found");
  if (values.artist) {
    const chip = el("a", { class: "chip", href: address({ ...values, artist: "" }),
      title: "Show all artists" }, `${values.artist} ×`);
    line.append(" ", chip);
  }
}

export function showList(values, place) {
  document.title = "Library · cortege";
  left = place;
  fill(values);
  if (shown === place) {
    scrollTo(0, scrolled);
    refreshTracks(); // their playlists may have been changed in the meantime
    return;
  }
  shown = place;
  scrollTo(0, 0);
  load = new Loading(values);
  load.next();
  refreshTracks();
}

const refreshTracks = () => load.tracks().catch((e) => console.error(e));

/** Put the values into the form. */
function fill(values) {
  if (document.activeElement !== form.q) form.q.value = values.q ?? "";
  for (const name of ["genre", "years", "sort"]) {
    const select = form[name];
    const value = values[name] || (name === "sort" ? "artist" : "");
    // A single year is not among the choices, and a genre may be gone.
    if (![...select.options].some((o) => o.value === value)) select.append(new Option(value, value));
    select.value = value;
    select.classList.toggle("on", name !== "sort" && value !== "");
  }
}

function changed(replace) {
  const values = Object.fromEntries(new FormData(form));
  if (values.sort === "artist") delete values.sort;
  const artist = parameters().artist;
  const place = address({ ...values, artist });
  // Typing changes the entry in the history instead of adding one per letter.
  if (replace) history.replaceState(null, "", place);
  else history.pushState(null, "", place);
  showList(parameters(), location.hash);
}

// The page of an album

let open = null; // the id of the album that is shown

export async function showAlbum(id) {
  const page = $("#album");
  page.replaceChildren();
  open = null;
  scrollTo(0, 0);
  const place = location.hash;
  let album;
  try {
    album = await get(`/api/albums/${encodeURIComponent(id)}`);
  } catch (e) {
    page.append(el("p", {}, `The album could not be loaded (${e.message}).`));
    return;
  }
  if (location.hash !== place) return;
  open = id;
  document.title = `${album.title} · cortege`;
  page.append(
    el("div", { class: "top" }, el("div", { "data-album": album.id }, cover(album, 800)), facts(album)),
    el("table", {}, el("tbody", {}, ...rows(album))));
}

/** Another version of a playlist has been saved. */
async function saved() {
  if (!$("#list").hidden) return refreshTracks();
  if ($("#album").hidden || !open) return;
  const id = open;
  const album = await get(`/api/albums/${encodeURIComponent(id)}`);
  if (open === id) $("#album tbody").replaceChildren(...rows(album));
}
desk.addEventListener("saved", () => saved().catch((e) => console.error(e)));

function links(names, make) {
  return names.flatMap((name, i) => [i ? ", " : null, el("a", { href: make(name) }, name)]);
}

function facts(album) {
  const edition = album.edition_date ? `, this edition ${album.edition_date.slice(0, 4)}` : "";
  const present = album.tracks.filter((t) => !t.missing).length;
  return el("div", {},
    el("h1", {}, album.title),
    el("p", { class: "artist" }, ...links(album.artist, (artist) => address({ artist }))),
    album.year
      ? el("p", { class: "facts" }, el("a", { href: address({ years: String(album.year) }) }, String(album.year)), edition)
      : null,
    album.genres.length
      ? el("p", { class: "facts" }, ...links(album.genres, (genre) => address({ genre })))
      : null,
    el("p", { class: "facts" }, [count(present, "track"), duration(album.duration || null), formats(album)].filter(Boolean).join(" · ")),
    album.gone ? el("p", { class: "facts" }, "This album is no longer in the library.") : null,
    el("p", { class: "facts folder" }, album.folder),
    present ? el("button", { type: "button", class: "whole", "data-add-album": album.id }, "Add all to the playlist") : null);
}

function formats(album) {
  const all = album.tracks.filter((t) => t.format).map((t) => {
    const rate = t.sample_rate ? `${t.sample_rate / 1000} kHz` : "";
    const depth = t.bit_depth ? `${t.bit_depth} bit` : "";
    return [t.format.toUpperCase(), depth, rate].filter(Boolean).join(" ");
  });
  return [...new Set(all)].join(", ");
}

const day = (time) => new Date(time * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

function rows(album) {
  const discs = new Set(album.tracks.map((t) => t.disc));
  const refs = new Map(tracksOf(album).map((t) => [t.data.id, remember(t)]));
  const out = [];
  let disc = null;
  let number = 0;
  for (const t of album.tracks) {
    if (discs.size > 1 && t.disc !== disc) {
      disc = t.disc;
      number = 0;
      out.push(el("tr", {}, el("th", { colspan: 4 }, disc ? `Disc ${disc}` : "Other tracks")));
    }
    number += 1;
    const artist = t.artist.length ? t.artist : album.artist;
    const same = t.composer.join() === artist.join();
    const credits = [
      t.composer.length && !same ? `Written by ${t.composer.join(", ")}` : null,
      t.conductor.length ? `Conducted by ${t.conductor.join(", ")}` : null,
      t.performer.length ? `With ${t.performer.join(", ")}` : null,
      t.date && !album.date?.startsWith(t.date.slice(0, 4)) ? t.date.slice(0, 4) : null,
    ].filter(Boolean).join(" · ");
    const played = t.plays
      ? `Played ${t.plays === 1 ? "once" : count(t.plays, "time")}, last on ${t.played_on}, ${day(t.played)}` : "";
    const lines = [t.artist.join(", "), credits, played, t.missing ? "The file is missing" : ""].filter(Boolean);
    const ref = refs.get(t.id);
    out.push(el("tr", { class: t.missing ? "missing" : null, "data-ref": ref },
      el("td", { class: "number" }, String(number)),
      el("td", {}, t.title, ...lines.map((c) => el("span", { class: "sub" }, c)), uses(`${album.id}/${t.id}`, t.playlists)),
      el("td", { class: "time" }, duration(t.duration)),
      el("td", { class: "buttons" }, ref ? tools(find(ref)) : null)));
  }
  return out;
}

// State of the library

let before = null; // the scan as last seen

async function status() {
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

async function choices() {
  const { genres, decades } = await get("/api/choices");
  form.genre.replaceChildren(new Option("All genres", ""),
    ...genres.map((g) => new Option(`${g.name} (${g.albums})`, g.name)));
  form.years.replaceChildren(new Option("All years", ""),
    ...decades.map((d) => new Option(`${d.name}s (${d.albums})`, `${d.name}s`)));
}

async function refresh() {
  await choices();
  shown = null;
  if (!$("#list").hidden) showList(parameters(), location.hash);
}

/** What the address of the list says about search and filters. */
export const parameters = () => Object.fromEntries(new URLSearchParams(location.hash.split("?")[1] ?? ""));

let typing;
form.addEventListener("submit", (e) => e.preventDefault());
form.q.addEventListener("input", () => {
  clearTimeout(typing);
  typing = setTimeout(() => changed(true), 200);
});
for (const name of ["genre", "years", "sort"]) form[name].addEventListener("change", () => changed(false));
$("#rescan").addEventListener("click", async () => {
  await request("/api/library/scan", { method: "POST" });
  status();
});
addEventListener("scroll", () => {
  if (!$("#list").hidden) scrolled = scrollY;
  if (load && nearEnd()) load.next();
}, { passive: true });

export async function start() {
  await choices().catch((e) => console.error(e));
  status();
}
