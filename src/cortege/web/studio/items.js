// What a playlist can hold: tracks, and other playlists. Everything that is on the page is
// known here by its reference. An element with data-ref can be dragged into the playlist.

import { count, cover, duration, picture, plain } from "./common.js";

const LONG = 5; // seconds of silence within a track that a listener may take for a fault
const NOBODY = /^various( artists)?$/i; // the artist of a compilation

class Item {
  constructor(ref, data) {
    this.ref = ref;
    this.data = data;
  }
  get missing() {
    return false;
  }
  /** Names of the artists, as far as they are known. */
  get artists() {
    return [];
  }
  /** The same for every recording of a song by the same artists, null if it is not a track. */
  get song() {
    return null;
  }
  /** Whether it comes right after another one on their album. */
  continues() {
    return false;
  }
  /** What there is to say about a long silence in the middle of it, or null. */
  get silence() {
    return null;
  }
  /** Whether it can be listened to on its own. */
  get audible() {
    return false;
  }
  /** Whether a click opens it instead of selecting it. */
  get opens() {
    return false;
  }
  /** The address of the page with its album, or null. */
  get page() {
    return null;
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
  get artists() {
    return this.data.artist.filter((name) => !NOBODY.test(name));
  }
  get song() {
    return this.artists.length ? plain([this.title, ...this.artists].join("\n")) : this.ref;
  }
  continues(other) {
    return this.data.album.id === other.data.album?.id && this.data.position === other.data.position + 1;
  }
  get missing() {
    return Boolean(this.data.missing);
  }
  get silence() {
    const { start, length } = this.data.silence ?? { length: 0 };
    if (length < LONG) return null;
    return `${length < 60 ? `${Math.round(length)} s` : `${duration(length)} min`} of silence at ${duration(start)}`;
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
  get page() {
    return `#/album/${this.data.album.id}`;
  }
  get audible() {
    return !this.missing;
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
    return picture(this.data);
  }
}

/** How many tracks and playlists there are among some items, as a list of texts. */
export function amounts(items) {
  const lists = items.filter((item) => item instanceof Playlist).length;
  const tracks = items.length - lists;
  return [tracks ? count(tracks, "track") : null, lists ? count(lists, "playlist") : null].filter(Boolean);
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
    position: t.position,
    artist: t.artist.length ? t.artist : artist,
    duration: t.duration,
    silence: t.silence,
    album: { id, title, artist, year, cover },
  }));
}

export const length = (item) => duration(item?.length.average);
