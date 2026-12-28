// What a playlist can hold: tracks, and other playlists. Everything that is on the page is
// known here by its reference. An element with data-ref can be dragged into the playlist.

import { count, cover, duration, el } from "../common.js";

class Item {
  constructor(ref, data) {
    this.ref = ref;
    this.data = data;
  }
  get missing() {
    return false;
  }
  /** Whether a click opens it instead of selecting it. */
  get opens() {
    return false;
  }
}

export class Track extends Item {
  constructor(data) {
    super(`${data.album.id}/${data.id}`, data);
  }
  get title() {
    return this.data.title;
  }
  get subtitle() {
    return this.data.artist.join(", ");
  }
  get hint() {
    return `${this.title}\n${this.subtitle}\n${this.data.album.title}`;
  }
  get missing() {
    return Boolean(this.data.missing);
  }
  /** What the search in the playlist looks at. */
  get words() {
    return this.hint;
  }
  get length() {
    const own = this.data.duration ?? 0;
    return { shortest: own, average: own, longest: own };
  }
  picture() {
    return cover(this.data.album, 96);
  }
  buttons() {
    return [listenButton(this)];
  }
}

export class Playlist extends Item {
  static ref = (id) => `playlist:${id}`;
  constructor(data) {
    super(Playlist.ref(data.id), data);
  }
  /** The number in a reference, or null if it is that of a track. */
  static id(ref) {
    return ref.startsWith("playlist:") ? Number(ref.slice(9)) : null;
  }
  get title() {
    return this.data.name;
  }
  get subtitle() {
    return count(this.data.tracks, "track");
  }
  get hint() {
    return `${this.title}\n${this.subtitle}\nClick to open it`;
  }
  get opens() {
    return true;
  }
  get words() {
    return this.title;
  }
  get length() {
    const { shortest, duration: average, longest } = this.data;
    return { shortest, average, longest };
  }
  contains(id) {
    return this.data.parts.includes(id);
  }
  picture() {
    const { covers } = this.data;
    // Always four, or a playlist with one cover would look like a track. Two are put crosswise.
    const four = covers.length === 2 ? [0, 1, 1, 0] : [0, 1, 2, 3];
    const pictures = covers.length ? four.map((i) => el("img", { src: `${covers[i % covers.length]}?size=96`, alt: "" })) : [];
    return el("span", { class: "cover mosaic" }, ...(pictures.length ? pictures : ["♪"]));
  }
  buttons() {
    return [];
  }
}

const known = new Map();

export const find = (ref) => known.get(ref);

export function remember(item) {
  known.set(item.ref, item);
  return item.ref;
}

/** Tracks as the search returns them, for the page of an album. */
export function tracksOf(album) {
  const { id, title, artist, year, cover } = album;
  return album.tracks.filter((t) => !t.missing).map((t) => new Track({
    id: t.id,
    title: t.title,
    artist: t.artist.length ? t.artist : artist,
    duration: t.duration,
    track_gain: t.track_gain,
    album: { id, title, artist, year, cover },
  }));
}

const listenButton = (item) => el("button", { type: "button", class: "small", "data-preview": item.ref,
  title: "Listen", "aria-label": `Listen to ${item.title}` }, "▶\ufe0e");

const addButton = (item) => el("button", { type: "button", class: "small", "data-add": item.ref,
  title: "Add to the playlist", "aria-label": `Add ${item.title} to the playlist` }, "+");

/** The buttons of an item outside of the playlist. */
export const tools = (item) => el("span", { class: "tools" }, ...item.buttons(), addButton(item));

export const length = (item) => duration(item?.length.average);
