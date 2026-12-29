// The studio, for those who run the channels. Which page is shown is in the address after
// the "#", so links and the back button work, and the player and the playlist being edited
// stay when the page changes.

import * as album from "./album.js";
import * as bar from "./bar.js";
import { $, get, showAccount, user } from "./common.js";
import { desk } from "./editor/desk.js";
import * as library from "./library.js";
import * as onAir from "./on-air.js";
import * as playlists from "./playlists.js";
import { previewed } from "./preview.js";
import * as scan from "./scan.js";
import * as settings from "./settings.js";

const PAGES = ["on-air", "list", "album", "playlists", "settings"];

function route() {
  const hash = location.hash || "#/";
  const chosen = hash.match(/^#\/album\/([^/?]+)$/);
  const page = chosen ? "album"
    : hash.startsWith("#/library") ? "list"
      : hash === "#/playlists" ? "playlists"
        : hash === "#/settings" ? "settings" : "on-air";
  for (const id of PAGES) $(`#${id}`).hidden = id !== page;
  const browsing = page === "list" || page === "album";
  $("#filter").hidden = !browsing;
  const here = browsing ? "#/library" : ["playlists", "settings"].includes(page) ? `#/${page}` : "#/";
  // It leads back to the search that was left, and from there to all albums.
  $("#to-library").href = page === "list" ? "#/library" : library.last();
  for (const link of document.querySelectorAll("nav a, #gear")) {
    if (link.getAttribute("href").split("?")[0] === here) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (chosen) album.show(decodeURIComponent(chosen[1]));
  else if (page === "list") library.showList(library.parameters(), hash);
  else if (page === "playlists") playlists.show();
  else if (page === "settings") settings.show();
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
Object.assign(user, visitor.me);

history.scrollRestoration = "manual";
addEventListener("hashchange", route);
await Promise.all([library.start(), bar.start({
  instead: previewed,
  link: (track) => (track.clip ? null : `#/album/${track.album.id}`),
}), desk.restore()]);
scan.status();
route();
