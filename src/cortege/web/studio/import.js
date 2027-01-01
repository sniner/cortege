// Playlists from a file that the studio has exported.

import { $, choose, count, el, send, toast } from "./common.js";
import { desk } from "./editor/desk.js";

const NAMES = 8; // that are listed, for the rest there is a number

/** Let the user choose a file and import it. done() is called if something was stored. */
export function importing(done) {
  choose(".json,application/json", async (file) => {
    try {
      await read(file, done);
    } catch (e) {
      toast(`Not imported: ${e.message}.`);
    }
  });
}

async function read(file, done) {
  const backup = await file.text().then(JSON.parse).catch(() => null);
  if (backup?.cortege !== "playlists") throw new Error(`${file.name} is not a file with exported playlists`);
  const plan = await send("POST", "/api/playlists/import", backup);
  if (!plan.new.length && !plan.changed.length) return toast("Nothing to import, all of it is here already.");
  const existing = plan.changed.length || plan.unknown.length ? await ask(file.name, plan) : "replace";
  if (!existing) return;
  const { new: added, changed, outer } = await send("POST", `/api/playlists/import?existing=${existing}`, backup);
  // The one that is open may have been replaced.
  if (outer.length === 1) await desk.open(outer[0]);
  else await desk.reload();
  await done();
  toast(`Imported: ${list([...added, ...changed])}.`);
}

const list = (names) => names.length > NAMES
  ? `${names.slice(0, NAMES - 1).join(", ")} and ${count(names.length - NAMES + 1, "other")}` : names.join(", ");

/** Ask what to do with the playlists that are not as in the file. Return "replace", "copy"
 * or null. */
function ask(name, plan) {
  const { new: added, changed, unknown } = plan;
  const dialog = $("#import");
  $("#import-title").textContent = `Import ${name}`;
  $("#import-facts").replaceChildren(...[
    changed.length ? ["Already here, but different", list(changed)] : null,
    added.length ? ["Will be added", list(added)] : null,
    unknown.length ? ["No longer in the library, shown as missing", list(unknown)] : null,
  ].filter(Boolean).flatMap(([what, names]) => [el("dt", {}, what), el("dd", {}, names)]));
  $("#import-about").hidden = $("#import-copy").hidden = !changed.length;
  $("#import-replace").textContent = changed.length ? "Replace" : "Import";
  dialog.returnValue = "";
  dialog.showModal();
  return new Promise((answer) => {
    dialog.onclose = () => answer(dialog.returnValue || null);
  });
}
