// Harbour service worker: makes the app installable and shows a friendly
// page when there's no connection. Pages and data always come from the
// network first, so a new deploy is visible straight away.
const CACHE = "harbour-offline-v1";
const OFFLINE = ["/offline.html", "/icons/icon-192.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(OFFLINE)));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key)))),
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  if (event.request.mode !== "navigate") return; // API calls and files: browser default
  event.respondWith(fetch(event.request).catch(() => caches.match("/offline.html")));
});
