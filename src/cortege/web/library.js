// The media library: a list of albums with search and filters, and a page per album.
// What is shown is in the address after the "#", so links and the back button work.

const PAGE = 100;
const $ = (selector) => document.querySelector(selector);
const form = $("#filter");

/** Make an element; children that are null are left out. */
function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (value != null) node.setAttribute(name, value);
  }
  node.append(...children.filter((c) => c != null));
  return node;
}

async function get(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json();
}

const count = (n, one, many = `${one}s`) => `${n.toLocaleString("en")} ${n === 1 ? one : many}`;

function duration(seconds) {
  if (seconds == null) return "";
  const s = Math.round(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor(s / 60) % 60;
  const rest = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${rest}` : `${m}:${rest}`;
}

function address(values) {
  const query = new URLSearchParams(Object.entries(values).filter(([, v]) => v));
  return query.size ? `#/?${query}` : "#/";
}

function cover(album, size) {
  const box = el("span", { class: "cover" });
  const letter = album.title.trim().charAt(0).toUpperCase();
  if (!album.cover) {
    box.append(letter);
    return box;
  }
  const image = el("img", { src: `${album.cover}?size=${size}`, alt: "", loading: "lazy" });
  image.addEventListener("error", () => box.replaceChildren(letter));
  box.append(image);
  return box;
}

// The list

let shown = null; // the address the list was filled for
let load = null; // the running or finished loading of the list
let scrolled = 0;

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
  return el("a", { class: "item", href: `#/album/${album.id}` },
    cover(album, 320),
    el("span", { class: "title", title: album.title }, album.title),
    el("span", { class: "sub", title: album.artist.join(", ") }, album.artist.join(", ")),
    el("span", { class: "sub" }, album.year ? String(album.year) : "\u00a0"));
}

function track(t) {
  return el("li", {}, el("a", { href: `#/album/${t.album.id}` },
    cover(t.album, 96),
    el("span", { class: "text" }, t.title,
      el("span", { class: "sub" }, `${t.artist.join(", ")} · ${t.album.title}`)),
    el("span", { class: "time" }, duration(t.duration))));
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

function showList(values, place) {
  $("#album").hidden = true;
  $("#list").hidden = false;
  document.title = "cortege";
  fill(values);
  if (shown === place) {
    scrollTo(0, scrolled);
    return;
  }
  shown = place;
  scrollTo(0, 0);
  load = new Loading(values);
  load.next();
  load.tracks().catch((e) => console.error(e));
}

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
  const artist = current().values?.artist;
  const place = address({ ...values, artist });
  // Typing changes the entry in the history instead of adding one per letter.
  if (replace) history.replaceState(null, "", place);
  else history.pushState(null, "", place);
  route();
}

// The page of an album

async function showAlbum(id) {
  if (!$("#list").hidden) scrolled = scrollY;
  $("#list").hidden = true;
  const page = $("#album");
  page.hidden = false;
  page.replaceChildren();
  scrollTo(0, 0);
  let album;
  try {
    album = await get(`/api/albums/${encodeURIComponent(id)}`);
  } catch (e) {
    page.append(el("p", {}, `The album could not be loaded (${e.message}).`));
    return;
  }
  if (current().album !== id) return;
  document.title = `${album.title} · cortege`;
  page.append(
    el("div", { class: "top" }, cover(album, 800), facts(album)),
    el("table", {}, el("tbody", {}, ...rows(album))));
}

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
    el("p", { class: "facts folder" }, album.folder));
}

function formats(album) {
  const all = album.tracks.filter((t) => t.format).map((t) => {
    const rate = t.sample_rate ? `${t.sample_rate / 1000} kHz` : "";
    const depth = t.bit_depth ? `${t.bit_depth} bit` : "";
    return [t.format.toUpperCase(), depth, rate].filter(Boolean).join(" ");
  });
  return [...new Set(all)].join(", ");
}

function rows(album) {
  const discs = new Set(album.tracks.map((t) => t.disc));
  const out = [];
  let disc = null;
  let number = 0;
  for (const t of album.tracks) {
    if (discs.size > 1 && t.disc !== disc) {
      disc = t.disc;
      number = 0;
      out.push(el("tr", {}, el("th", { colspan: 3 }, disc ? `Disc ${disc}` : "Other tracks")));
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
    const lines = [t.artist.join(", "), credits, t.missing ? "The file is missing" : ""].filter(Boolean);
    out.push(el("tr", { class: t.missing ? "missing" : null },
      el("td", { class: "number" }, String(number)),
      el("td", {}, t.title, ...lines.map((c) => el("span", { class: "sub" }, c))),
      el("td", { class: "time" }, duration(t.duration))));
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
  route();
}

// Which page

function current() {
  const hash = location.hash || "#/";
  const album = hash.match(/^#\/album\/([^/?]+)$/);
  if (album) return { album: decodeURIComponent(album[1]) };
  return { values: Object.fromEntries(new URLSearchParams(hash.split("?")[1] ?? "")), place: hash };
}

function route() {
  const { album, values, place } = current();
  if (album) showAlbum(album);
  else showList(values, place);
}

history.scrollRestoration = "manual";
let typing;
form.addEventListener("submit", (e) => e.preventDefault());
form.q.addEventListener("input", () => {
  clearTimeout(typing);
  typing = setTimeout(() => changed(true), 200);
});
for (const name of ["genre", "years", "sort"]) form[name].addEventListener("change", () => changed(false));
$("#rescan").addEventListener("click", async () => {
  await fetch("/api/library/scan", { method: "POST" });
  status();
});
addEventListener("scroll", () => {
  if (!$("#list").hidden) scrolled = scrollY;
  if (load && nearEnd()) load.next();
}, { passive: true });
addEventListener("hashchange", route);

await choices().catch((e) => console.error(e));
route();
status();
