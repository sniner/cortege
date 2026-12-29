// What the pages of the studio use in addition.

import { $ } from "../common.js";

export * from "../common.js";

/** The account that uses the studio. app.js sets it before the pages are shown. */
export const user = { name: "", role: "edit" };

/** Without case and accents, as the search of the library compares. */
export const plain = (text) => text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();

export function toast(text, stay = false) {
  const box = $("#toast");
  box.textContent = text ?? "";
  box.hidden = !text;
  clearTimeout(toast.timer);
  if (text && !stay) toast.timer = setTimeout(() => (box.hidden = true), 4000);
}
