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

/** fetch() for the service. If nobody is signed in, the page is left for the login, which
 * leads back here, and there is no answer. */
export async function request(path, options) {
  const response = await fetch(path, options);
  if (response.status !== 401) return response;
  leaving = true;
  const here = location.pathname + location.search + location.hash;
  location.replace(`/login/?${new URLSearchParams({ next: here })}`);
  return new Promise(() => {});
}

let leaving = false;
// The browser may show the page again as it was when it was left.
addEventListener("pageshow", (e) => e.persisted && leaving && location.reload());

export async function get(path, options) {
  const response = await request(path, options);
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json();
}

/** Send JSON; the error has the reason the service gives. */
export async function send(method, path, body) {
  const response = await request(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body && JSON.stringify(body),
  });
  if (response.status === 204) return null;
  const answer = await response.json().catch(() => ({}));
  if (response.ok) return answer;
  const error = new Error(reason(answer) ?? `error ${response.status}`);
  error.status = response.status;
  throw error;
}

/** What the service says about a request it refuses. */
export const reason = ({ detail }) => (typeof detail === "string" ? detail : detail?.[0]?.msg);

export const count = (n, one, many = `${one}s`) => `${n.toLocaleString("en")} ${n === 1 ? one : many}`;

/** A button for deleting: the first click asks, the second one calls remove(). With a symbol
 * it shows that instead of the word. */
export function deleting(name, remove, symbol = null) {
  const button = el("button", { type: "button", "aria-label": `Delete ${name}`, title: symbol && "Delete",
    class: symbol && "symbol" }, symbol ?? "Delete");
  let sure = false;
  button.addEventListener("click", () => {
    if (sure) return remove();
    sure = true;
    button.textContent = "Really delete?";
    button.classList.remove("symbol");
    button.classList.add("main");
    setTimeout(() => {
      sure = false;
      button.replaceChildren(symbol ?? "Delete");
      button.classList.toggle("symbol", symbol !== null);
      button.classList.remove("main");
    }, 4000);
  });
  return button;
}

/** A moment, given as Unix time. */
export const date = (time) => new Date(time * 1000).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });

/** Put a link to the account, or to the login, into the bar of the page. */
export function showAccount({ me }) {
  const link = $("#me");
  link.textContent = me ? me.name : "Sign in";
  link.href = me ? "/account/" : "/login/";
  link.hidden = false;
}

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

/** The picture of a playlist or a channel: its own one, or else four covers from it, or its
 * first letter on a color. box is the class that gives it its size on the page. */
export function picture({ icon, covers, name }, box = "cover", size = 96) {
  const node = el("span", { class: box, "aria-hidden": "true" });
  if (icon) {
    node.append(el("img", { src: icon, alt: "" }));
  } else if (covers.length) {
    // Always four, or a playlist with one cover would look like a track. Two are put crosswise.
    const four = covers.length === 2 ? [0, 1, 1, 0] : [0, 1, 2, 3];
    node.classList.add("mosaic");
    node.append(...four.map((i) => el("img", { src: `${covers[i % covers.length]}?size=${size}`, alt: "" })));
  } else {
    let hue = 0;
    for (const c of name) hue = (hue * 31 + c.codePointAt(0)) % 360;
    node.classList.add("letter");
    node.append(name.trim().charAt(0).toUpperCase());
    node.style.background = `hsl(${hue} 45% 38%)`;
  }
  return node;
}
