// The two views of the library: albums to browse by their covers, and tracks as a list. Each
// says where its items come from, how they can be ordered and how one is drawn. Everything
// else is the same for both, see library.js.

import { tools } from "./add-button.js";
import { cover, duration, el } from "./common.js";
import { Track, remember } from "./items.js";
import { uses } from "./uses.js";

const SORTS = [
  ["artist", "By artist"],
  ["title", "By title"],
  ["year", "Oldest first"],
  ["-year", "Newest first"],
  ["-added", "Recently added"],
  ["-plays", "Most played"],
];

const albums = {
  name: "albums",
  path: "/api/albums",
  /** The orders to choose from. The first one is the default. */
  sorts: () => SORTS,
  /** Whether an item shows the playlists it is in. */
  listsPlaylists: false,
  draw: (album) => el("a", { class: "item", href: `#/album/${album.id}`, "data-album": album.id },
    cover(album, 320),
    el("span", { class: "title", title: album.title }, album.title),
    el("span", { class: "sub", title: album.artist.join(", ") }, album.artist.join(", ")),
    el("span", { class: "sub" }, album.year ? String(album.year) : "\u00a0")),
};

const tracks = {
  name: "tracks",
  path: "/api/tracks",
  sorts: (query) => (query ? [["match", "Best match"], ...SORTS] : SORTS),
  listsPlaylists: true,
  draw(data) {
    const track = new Track(data);
    const ref = remember(track);
    const origin = [data.artist.join(", "), data.album.title, data.year].filter(Boolean).join(" · ");
    return el("li", { "data-ref": ref }, el("a", { href: `#/album/${data.album.id}` },
      cover(data.album, 96),
      el("span", { class: "text" }, data.title, el("span", { class: "sub" }, origin)),
      el("span", { class: "time" }, duration(data.duration))), tools(track), uses(ref, data.playlists));
  },
};

export const VIEWS = { albums, tracks };
