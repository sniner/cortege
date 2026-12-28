// What the pages of the studio use in addition.

import { $ } from "../common.js";

export * from "../common.js";

export function toast(text, stay = false) {
  const box = $("#toast");
  box.textContent = text ?? "";
  box.hidden = !text;
  clearTimeout(toast.timer);
  if (text && !stay) toast.timer = setTimeout(() => (box.hidden = true), 4000);
}
