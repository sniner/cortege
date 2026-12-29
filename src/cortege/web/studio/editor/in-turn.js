// Opening, saving and moving, one after the other.

let last = Promise.resolve();

/** Run an action after all the earlier ones and return what it returns. A playlist that is
 * opened while it is being saved would be an old version, and its changes would be lost. The
 * action must not wait for another one that is in turn. */
export function inTurn(action) {
  const result = last.then(action);
  last = result.catch(() => {});
  return result;
}
