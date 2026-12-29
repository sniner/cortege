// Moving something from one playlist to another one.

import { Playlist } from "../items.js";
import { Draft } from "./draft.js";
import { END } from "./graph.js";
import { inTurn } from "./in-turn.js";

/** Whether nodes of a draft (a set of ids) can be moved to another playlist, given by its id. */
export function fits(draft, ids, list) {
  const items = [...ids].map(draft.item);
  return list !== draft.id && !items.some((item) => item instanceof Playlist && item.contains(list));
}

/** Move nodes of a draft to the end of another playlist. That one is saved at once, unless
 * it has other changes that are not saved. The nodes are removed here last, so they cannot
 * get lost. Return the name of the other one and whether it was saved. */
export function moveTo(draft, ids, list) {
  return inTurn(async () => {
    // Until it is stored there it is still shown here, and may have been dragged twice.
    const part = draft.graph.part(ids);
    if (!part.size) throw new Error("it is no longer in this playlist");
    const other = await Draft.open(list);
    const clean = !other.dirty;
    try {
      other.insert({ how: "before", id: END }, part);
      if (clean) await other.save();
      else other.keep();
    } catch (e) {
      if (clean) other.abandon();
      throw e;
    }
    draft.change(draft.graph.without(ids));
    draft.keep();
    return { name: other.name, saved: clean };
  });
}
