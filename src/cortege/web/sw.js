// Shows a page of our own when the service cannot be reached. Everything else always comes
// from the service, so there is never an old version of the player.

const PAGE = "/offline/index.html";
const KEPT = [PAGE, "/offline/offline.js", "/style.css", "/forms.css", "/icon.svg"];

self.addEventListener("install", (e) => {
  self.skipWaiting();
  e.waitUntil(caches.open("offline").then((cache) => cache.addAll(KEPT)));
});
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

self.addEventListener("fetch", (e) => {
  const { request } = e;
  const { origin, pathname } = new URL(request.url);
  if (request.method !== "GET" || origin !== location.origin) return;
  if (request.mode === "navigate") e.respondWith(page(request));
  else if (KEPT.includes(pathname)) e.respondWith(kept(request, pathname));
});

async function page(request) {
  try {
    const response = await fetch(request);
    // What a proxy answers if cortege does not run behind it.
    if (![502, 503, 504].includes(response.status)) return response;
  } catch {
    // no connection
  }
  return (await caches.match(PAGE)) ?? Response.error();
}

async function kept(request, pathname) {
  try {
    const response = await fetch(request);
    if (response.ok) {
      const copy = response.clone();
      caches.open("offline").then((cache) => cache.put(pathname, copy));
    }
    return response;
  } catch {
    return (await caches.match(pathname)) ?? Response.error();
  }
}
