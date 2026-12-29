// Moving something from one playlist to another one.

import { Playlist } from "../items.js";
import { Draft } from "./draft.js";
import { END, Graph } from "./graph.js";

/** Whether a node of a draft can be moved to another playlist, given by its id. */
export function fits(draft, node, list) {
  const item = draft.item(node);
  return list !== draft.id && !(item instanceof Playlist && item.contains(list));
}

/** Move a node of a draft to the end of another playlist. That one is saved at once, unless
 * it has other changes that are not saved. The node is removed here last, so it cannot get
 * lost. Return the name of the other one and whether it was saved. */
export async function moveTo(draft, node, list) {
  const other = await Draft.open(list);
  const clean = !other.dirty;
  try {
    other.insert({ how: "before", id: END }, Graph.chain([draft.graph.nodes[node]]));
    if (clean) await other.save();
    else other.keep();
  } catch (e) {
    if (clean) other.abandon();
    throw e;
  }
  if (draft.graph.has(node)) draft.change(draft.graph.remove(node));
  return { name: other.name, saved: clean };
}
