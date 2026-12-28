// The studio, for those who run the channels. Which page is shown is in the address after
// the "#", so links and the back button work, and the player and the playlist being edited
// stay when the page changes.

import * as bar from "./bar.js";
import { $, get, showAccount } from "./common.js";
import { desk } from "./editor/desk.js";
import * as library from "./library.js";
import * as onAir from "./on-air.js";
import * as playlists from "./playlists.js";
import { previewed } from "./preview.js";

const PAGES = ["on-air", "list", "album", "playlists"];

function route() {
  const hash = location.hash || "#/";
  const album = hash.match(/^#\/album\/([^/?]+)$/);
  const page = album ? "album"
    : hash.startsWith("#/library") ? "list"
      : hash === "#/playlists" ? "playlists" : "on-air";
  for (const id of PAGES) $(`#${id}`).hidden = id !== page;
  const browsing = page === "list" || page === "album";
  $("#filter").hidden = $("footer").hidden = !browsing;
  const here = browsing ? "#/library" : page === "playlists" ? "#/playlists" : "#/";
  for (const link of document.querySelectorAll("nav a")) {
    if (link.getAttribute("href") === here) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (album) library.showAlbum(decodeURIComponent(album[1]));
  else if (page === "list") library.showList(library.parameters(), hash);
  else if (page === "playlists") playlists.show();
  else onAir.show();
}

// The playlist and the player keep their place while the page is scrolled.
const heights = new ResizeObserver(() => {
  const style = document.documentElement.style;
  style.setProperty("--above", `${$("header").offsetHeight}px`);
  style.setProperty("--below", `${$("#player").offsetHeight}px`);
});
heights.observe($("header"));
heights.observe($("#player"));

// Only editors get any further. Listeners have the web player.
const visitor = await get("/api/me");
if (visitor.me?.role === "listen") {
  location.replace("/");
  await new Promise(() => {});
}
showAccount(visitor);

history.scrollRestoration = "manual";
addEventListener("hashchange", route);
await Promise.all([library.start(), bar.start({
  instead: previewed,
  link: (track) => (track.clip ? null : `#/album/${track.album.id}`),
}), desk.restore()]);
route();
