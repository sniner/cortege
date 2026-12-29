// The line above the tracks: what is in the open playlist and how long it takes.

import { duration } from "../common.js";
import { amounts } from "../items.js";

const NONE = { length: { shortest: 0, average: 0, longest: 0 } };

const lengthOf = (draft) => (id) => (draft.item(id) ?? NONE).length;

/** For a simulated round, the ids of its nodes. */
export function round(draft, path) {
  const seconds = path.map(lengthOf(draft)).reduce((sum, { average }) => sum + average, 0);
  return `Simulated: ${path.length - 2} of ${draft.graph.size} · about ${duration(seconds)}`;
}

/** For the whole playlist. from is the name of the one it was opened from, if any. */
export function summary(draft, from) {
  const { graph, partOf } = draft;
  if (!graph.size) return "Empty. Drag tracks or albums from the library here, or use their + button.";
  const time = `about ${duration(graph.length(lengthOf(draft)).average)}`;
  const others = partOf.filter((name) => name !== from);
  return [...amounts(Object.keys(graph.nodes).map(draft.item)), time, others.length ? `also part of ${others.join(", ")}` : null].filter(Boolean).join(" · ");
}

/** How much the duration depends on the branches, or "" if it does not. */
export function range(draft) {
  const { shortest, longest } = draft.graph.length(lengthOf(draft));
  const [least, most] = [duration(shortest), duration(longest)];
  return least === most ? "" : `${least} to ${most}, depending on the branches`;
}
