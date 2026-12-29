// The page of an album.

import { tools } from "./add-button.js";
import { $, count, cover, duration, el, get } from "./common.js";
import { desk } from "./editor/desk.js";
import { find, remember, tracksOf } from "./items.js";
import { address } from "./library.js";
import { uses } from "./uses.js";

let open = null; // the id of the album that is shown

export async function show(id) {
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
    const ref = refs.get(t.id);
    const lines = [t.artist.join(", "), credits, played, find(ref)?.silence, t.missing ? "The file is missing" : ""].filter(Boolean);
    out.push(el("tr", { class: t.missing ? "missing" : null, "data-ref": ref },
      el("td", { class: "number" }, String(number)),
      el("td", {}, t.title, ...lines.map((c) => el("span", { class: "sub" }, c)), uses(`${album.id}/${t.id}`, t.playlists)),
      el("td", { class: "time" }, duration(t.duration)),
      el("td", { class: "buttons" }, ref ? tools(find(ref)) : null)));
  }
  return out;
}
