// What the pages of the studio use in addition.

import { $, el } from "../common.js";

export * from "../common.js";

/** The account that uses the studio. app.js sets it before the pages are shown. */
export const user = { name: "", role: "edit" };

/** Without case and accents, as the search of the library compares. */
export const plain = (text) => text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();

/** Let the user choose a file; then(file) gets it. */
export function choose(accept, then) {
  const field = el("input", { type: "file", accept });
  field.addEventListener("change", () => then(field.files[0]));
  field.click();
}

export function toast(text, stay = false) {
  const box = $("#toast");
  box.textContent = text ?? "";
  box.hidden = !text;
  clearTimeout(toast.timer);
  if (text && !stay) toast.timer = setTimeout(() => (box.hidden = true), 4000);
}
