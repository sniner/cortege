// What all pages use.

export const $ = (selector) => document.querySelector(selector);

/** Make an element; children that are null are left out. */
export function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (value != null) node.setAttribute(name, value);
  }
  node.append(...children.filter((c) => c != null));
  return node;
}

export async function get(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json();
}

export const count = (n, one, many = `${one}s`) => `${n.toLocaleString("en")} ${n === 1 ? one : many}`;

export function duration(seconds) {
  if (seconds == null) return "";
  const s = Math.round(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor(s / 60) % 60;
  const rest = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${rest}` : `${m}:${rest}`;
}

export function cover(album, size) {
  const box = el("span", { class: "cover" });
  const letter = album.title.trim().charAt(0).toUpperCase() || "♪";
  if (!album.cover) {
    box.append(letter);
    return box;
  }
  const image = el("img", { src: `${album.cover}?size=${size}`, alt: "", loading: "lazy" });
  image.addEventListener("error", () => box.replaceChildren(letter));
  box.append(image);
  return box;
}

/** The icon of a channel, or its first letter on a colour of its own. */
export function icon(channel) {
  const box = el("span", { class: "icon", "aria-hidden": "true" });
  if (channel.icon) {
    box.append(el("img", { src: channel.icon, alt: "" }));
    return box;
  }
  let hue = 0;
  for (const c of channel.name) hue = (hue * 31 + c.codePointAt(0)) % 360;
  box.append(channel.name.trim().charAt(0).toUpperCase());
  box.style.background = `hsl(${hue} 45% 38%)`;
  return box;
}
