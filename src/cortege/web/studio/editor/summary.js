// The line above the tracks: what is in the open playlist and how long it takes.

import { count, duration } from "../common.js";
import { Playlist } from "../items.js";

const NONE = { length: { shortest: 0, average: 0, longest: 0 } };

const lengthOf = (draft) => (id) => (draft.item(id) ?? NONE).length;

/** For a simulated round, the ids of its nodes. */
export function round(draft, path) {
  const seconds = path.map(lengthOf(draft)).reduce((sum, { average }) => sum + average, 0);
  return `Simulated round: ${path.length - 2} of ${draft.graph.size} · duration ${duration(seconds)}`;
}

/** For the whole playlist. from is the name of the one it was opened from, if any. */
export function summary(draft, from) {
  const { graph, partOf } = draft;
  if (!graph.size) return "Empty. Drag tracks or albums from the library here, or use their + button.";
  const items = Object.keys(graph.nodes).map((id) => draft.item(id));
  const lists = items.filter((item) => item instanceof Playlist).length;
  const number = [items.length - lists ? count(items.length - lists, "track") : null, lists ? count(lists, "playlist") : null];
  const { shortest, average, longest } = graph.length(lengthOf(draft));
  const [least, most] = [duration(shortest), duration(longest)];
  const time = least === most ? `duration ${least}` : `average duration ${duration(average)} (${least} to ${most})`;
  const others = partOf.filter((name) => name !== from);
  return [...number, time, others.length ? `also part of ${others.join(", ")}` : null].filter(Boolean).join(" · ");
}
