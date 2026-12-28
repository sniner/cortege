// Which page is shown. It is in the address after the "#", so links and the back button
// work, and the player goes on when the page changes.

import { $ } from "./common.js";
import * as library from "./library.js";
import * as radio from "./radio.js";

function route() {
  const hash = location.hash || "#/";
  const album = hash.match(/^#\/album\/([^/?]+)$/);
  const page = album ? "album" : hash.startsWith("#/library") ? "list" : "radio";
  for (const id of ["radio", "list", "album"]) $(`#${id}`).hidden = id !== page;
  $("#filter").hidden = $("footer").hidden = page === "radio";
  const [here, other] = page === "radio" ? ["#/", "#/library"] : ["#/library", "#/"];
  $(`nav a[href="${here}"]`).setAttribute("aria-current", "page");
  $(`nav a[href="${other}"]`).removeAttribute("aria-current");
  if (album) library.showAlbum(decodeURIComponent(album[1]));
  else if (page === "list") library.showList(library.parameters(), hash);
  else radio.show();
}

history.scrollRestoration = "manual";
addEventListener("hashchange", route);
await Promise.all([library.start(), radio.start()]);
route();
