// The list of the media library with search and filters. What is shown is in the address after
// the "#", so links and the back button work.

import { tools } from "./add-button.js";
import { $, count, cover, duration, el, get } from "./common.js";
import { desk } from "./editor/desk.js";
import { Track, remember } from "./items.js";
import { uses } from "./uses.js";

const PAGE = 100;
const form = $("#filter");

/** The address of the list with this search and these filters. */
export function address(values) {
  const query = new URLSearchParams(Object.entries(values).filter(([, v]) => v));
  return query.size ? `#/library?${query}` : "#/library";
}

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
desk.addEventListener("saved", () => {
  if (!$("#list").hidden) refreshTracks();
});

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

async function choices() {
  const { genres, decades } = await get("/api/choices");
  form.genre.replaceChildren(new Option("All genres", ""),
    ...genres.map((g) => new Option(`${g.name} (${g.albums})`, g.name)));
  form.years.replaceChildren(new Option("All years", ""),
    ...decades.map((d) => new Option(`${d.name}s (${d.albums})`, `${d.name}s`)));
}

/** Albums came in or changed. */
export async function refresh() {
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
addEventListener("scroll", () => {
  if (!$("#list").hidden) scrolled = scrollY;
  if (load && nearEnd()) load.next();
}, { passive: true });

export const start = () => choices().catch((e) => console.error(e));
