// What the pages of the studio use in addition.

import { $ } from "../common.js";

export * from "../common.js";

/** Send JSON; the error has the reason the service gives. */
export async function send(method, path, body) {
  const response = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body && JSON.stringify(body),
  });
  if (response.status === 204) return null;
  const answer = await response.json().catch(() => ({}));
  if (response.ok) return answer;
  const { detail } = answer;
  const error = new Error(typeof detail === "string" ? detail : detail?.[0]?.msg ?? `error ${response.status}`);
  error.status = response.status;
  throw error;
}

export function toast(text, stay = false) {
  const box = $("#toast");
  box.textContent = text ?? "";
  box.hidden = !text;
  clearTimeout(toast.timer);
  if (text && !stay) toast.timer = setTimeout(() => (box.hidden = true), 4000);
}
