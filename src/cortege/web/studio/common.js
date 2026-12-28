// What the pages of the studio use in addition.

import { $, el } from "../common.js";

export * from "../common.js";

/** Send JSON; the error has the reason the service gives. */
export async function send(method, path, body) {
  const response = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body && JSON.stringify(body),
  });
  if (response.status === 204) return null;
  const answer = await response.json().catch(() => ({}));
  if (response.ok) return answer;
  const { detail } = answer;
  const error = new Error(typeof detail === "string" ? detail : detail?.[0]?.msg ?? `error ${response.status}`);
  error.status = response.status;
  throw error;
}

export function toast(text, stay = false) {
  const box = $("#toast");
  box.textContent = text ?? "";
  box.hidden = !text;
  clearTimeout(toast.timer);
  if (text && !stay) toast.timer = setTimeout(() => (box.hidden = true), 4000);
}

/** Every track that is on the page, by the name it has in a playlist. An element with
 * data-ref or data-album can be dragged into the playlist. */
export const tracks = new Map();

export function remember(track) {
  const ref = `${track.album.id}/${track.id}`;
  tracks.set(ref, track);
  return ref;
}

/** Tracks as the search returns them, for the page of an album. */
export function tracksOf(album) {
  const { id, title, artist, year, cover } = album;
  return album.tracks.filter((t) => !t.missing).map((t) => ({
    id: t.id,
    title: t.title,
    artist: t.artist.length ? t.artist : artist,
    duration: t.duration,
    track_gain: t.track_gain,
    album: { id, title, artist, year, cover },
  }));
}

/** The buttons to listen to a track and to put it into the playlist. */
export function tools(ref) {
  const { title } = tracks.get(ref);
  return el("span", { class: "tools" },
    el("button", { type: "button", "data-preview": ref, title: "Listen", "aria-label": `Listen to ${title}` }, "▶\ufe0e"),
    el("button", { type: "button", "data-add": ref, title: "Add to the playlist", "aria-label": `Add ${title} to the playlist` }, "+"));
}
