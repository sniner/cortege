// The media library with search and filters, as albums or as tracks. What is shown is in the
// address after the "#", so links and the back button work.

import { $, el, get } from "./common.js";
import { desk } from "./editor/desk.js";
import { VIEWS } from "./views.js";

const PAGE = 100;
const MOST = 500; // items the service returns at once
const VIEW = "library-view"; // the one used last, in the storage of the browser
const form = $("#filter");

/** The address of the library with this view, search and filters. Without a view it is the
 * one that was used last. */
export function address({ view, ...values }) {
  const query = new URLSearchParams(Object.entries({ view, ...values }).filter(([, v]) => v));
  return query.size ? `#/library?${query}` : "#/library";
}

/** What an address says about view, search and filters. */
const parameters = (place) => Object.fromEntries(new URLSearchParams(place.split("?")[1] ?? ""));

let shown = null; // the address the list was filled for
let load = null; // the running or finished loading of the list
let scrolled = 0;
let typing = null; // the timer that waits for the end of it

let left = address({ view: VIEWS[localStorage.getItem(VIEW)]?.name ?? "albums" });
/** The address of the library as it was last seen. */
export const last = () => left;
/** The same view without search and filters. */
export const everything = () => address({ view: parameters(left).view });

class Loading {
  constructor(values) {
    this.values = values;
    this.view = VIEWS[values.view];
    this.box = $(`#${this.view.name}`);
    this.offset = 0;
    this.total = Infinity;
    this.busy = false;
  }

  get current() { return load === this; }

  fetch(view, offset, limit) {
    const { q, genre, artist, years, sort } = this.values;
    const [from, to] = range(years);
    const query = new URLSearchParams({ offset, limit });
    for (const [k, v] of Object.entries({ q, genre, artist, from, to })) if (v) query.set(k, v);
    query.set("sort", order(view, q, sort));
    return get(`${view.path}?${query}`);
  }

  async next() {
    if (this.busy || this.offset >= this.total) return;
    this.busy = true;
    try {
      const page = await this.fetch(this.view, this.offset, PAGE);
      if (!this.current) return;
      if (this.offset === 0) this.begin(page.total);
      this.box.append(...page.items.map(this.view.draw));
      this.total = page.total;
      this.offset += PAGE;
    } catch (e) {
      if (this.current) $("#result").textContent = `The ${this.view.name} could not be loaded (${e.message}).`;
      return;
    } finally {
      this.busy = false;
    }
    if (this.current && nearEnd()) this.next();
  }

  begin(total) {
    for (const { name } of Object.values(VIEWS)) {
      $(`#${name}`).replaceChildren();
      $(`#${name}`).hidden = name !== this.view.name;
    }
    number(this.view, total);
    describe(total, this.values);
  }

  /** How many items the other view has. */
  async others() {
    for (const view of Object.values(VIEWS)) {
      if (view === this.view) continue;
      const { total } = await this.fetch(view, 0, 0);
      if (this.current) number(view, total);
    }
  }

  /** Draw the items anew if their playlists may have been changed. */
  async refresh() {
    if (!this.view.listsPlaylists) return;
    for (let offset = 0; offset < this.offset; offset += MOST) {
      const { items } = await this.fetch(this.view, offset, Math.min(MOST, this.offset - offset));
      if (!this.current) return;
      items.forEach((item, i) => this.box.children[offset + i]?.replaceWith(this.view.draw(item)));
    }
  }
}

const nearEnd = () => !$("#list").hidden && $("#more").getBoundingClientRect().top < innerHeight * 2;

/** "1980s" is a decade, "1984" a year. */
function range(years) {
  if (!years) return [];
  const first = parseInt(years, 10);
  return years.endsWith("s") ? [first, first + 9] : [first, first];
}

/** The chosen order, or the default if the view does not have it. */
function order(view, query, sort) {
  const names = view.sorts(query).map(([name]) => name);
  return names.includes(sort) ? sort : names[0];
}

const tab = (view) => $(`#views [data-view=${view.name}]`);

function number(view, total) {
  tab(view).querySelector("span").textContent = total.toLocaleString("en");
}

function describe(total, values) {
  const line = $("#result");
  line.replaceChildren(...(total ? [] : [`No ${values.view} found `]));
  if (values.artist) {
    line.append(el("a", { class: "chip", href: address({ ...values, artist: "" }),
      title: "Show all artists" }, `${values.artist} ×`));
  }
}

export function show() {
  document.title = "Library · cortege";
  let values = parameters(location.hash);
  if (!VIEWS[values.view]) {
    values = { ...values, view: parameters(left).view };
    history.replaceState(null, "", address(values));
  }
  left = location.hash;
  localStorage.setItem(VIEW, values.view);
  fill(values);
  if (shown === left) {
    scrollTo(0, scrolled);
    refresh();
    return;
  }
  shown = left;
  scrollTo(0, 0);
  load = new Loading(values);
  load.next();
  load.others().catch((e) => console.error(e));
}

const refresh = () => load.refresh().catch((e) => console.error(e));
desk.addEventListener("saved", () => {
  if (!$("#list").hidden) refresh();
});

/** Put the values into the form. */
function fill(values) {
  const view = VIEWS[values.view];
  // While somebody is typing, the text in the field is newer than the address.
  if (!typing && form.q.value !== (values.q ?? "")) form.q.value = values.q ?? "";
  offer(form.genre, "All genres", choices.genres.map((g) => [g.name, g[view.name]]), values.genre);
  offer(form.years, "All years", choices.decades.map((d) => [`${d.name}s`, d[view.name]]), values.years);
  form.sort.replaceChildren(...view.sorts(values.q).map(([name, text]) => new Option(text, name)));
  form.sort.value = order(view, values.q, values.sort);
  for (const other of Object.values(VIEWS)) {
    tab(other).href = address({ ...values, view: other.name });
    if (other === view) tab(other).setAttribute("aria-current", "true");
    else tab(other).removeAttribute("aria-current");
  }
}

/** Fill a filter with its choices, each with the number of items it has in the view. */
function offer(select, all, offered, value = "") {
  select.replaceChildren(new Option(all, ""), ...offered.filter(([, n]) => n)
    .map(([name, n]) => new Option(`${name} (${n.toLocaleString("en")})`, name)));
  // A single year is not among the choices, and a genre may be gone.
  if (![...select.options].some((o) => o.value === value)) select.append(new Option(value, value));
  select.value = value;
  select.classList.toggle("on", value !== "");
}

/** Go to the address with one value changed. */
function change(name, value, replace = false) {
  const place = address({ ...parameters(left), [name]: value });
  // Typing changes the entry in the history instead of adding one per letter.
  if (replace && !$("#list").hidden) location.replace(place);
  else location.hash = place;
}

let choices = { genres: [], decades: [] };

/** Read the choices for the filters, and the list again if it is shown. */
export async function reload() {
  try {
    choices = await get("/api/choices");
  } catch (e) {
    console.error(e); // the search works without them
  }
  shown = null;
  if ($("#list").hidden) fill(parameters(left));
  else show();
}

form.addEventListener("submit", (e) => e.preventDefault());
const page = () => location.hash.split("?")[0];
form.q.addEventListener("input", () => {
  const place = page();
  clearTimeout(typing);
  typing = setTimeout(() => {
    typing = null;
    // Whoever has gone to another page in the meantime does not want to be called back.
    if (page() === place) change("q", form.q.value, true);
    else fill(parameters(left));
  }, 200);
});
for (const name of ["genre", "years", "sort"]) form[name].addEventListener("change", () => change(name, form[name].value));
addEventListener("scroll", () => {
  if (!$("#list").hidden) scrolled = scrollY;
  if (load && nearEnd()) load.next();
}, { passive: true });
