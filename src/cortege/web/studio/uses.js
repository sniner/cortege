// The names of the playlists a track is in, for the lists of the library.

import { el } from "./common.js";
import { desk } from "./editor/desk.js";

const NAMES = 3; // that are shown, the others after a click

/** The playlists a track is in. A click opens one at the track. */
export function uses(ref, playlists) {
  if (!playlists.length) return null;
  const names = playlists.map(({ playlist, name, times }) => {
    const again = times > 1 ? `, ${times} times in it: click again for the next one` : "";
    const button = el("button", { type: "button", title: `Show the track in ${name}${again}` },
      times > 1 ? `${name} (${times}×)` : name);
    button.onclick = () => desk.locate(playlist, ref);
    return button;
  });
  const line = el("span", { class: "sub uses" }, names.length === 1 ? "Playlist: " : "Playlists: ");
  const list = (buttons) => buttons.flatMap((button, i) => (i ? [", ", button] : [button]));
  const rest = names.splice(names.length > NAMES + 1 ? NAMES : names.length);
  line.append(...list(names));
  if (rest.length) {
    const more = el("button", { type: "button" }, `${rest.length} more`);
    more.onclick = () => more.replaceWith(...list(rest));
    line.append(", ", more);
  }
  return line;
}
