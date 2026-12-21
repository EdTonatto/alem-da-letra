// Cache only a generic offline document. Never cache authenticated pages,
// project metadata, audio, videos, credentials or API responses.
const CACHE = "studio-offline-v1";
const OFFLINE = "/static/mobile-offline.html";
self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.add(OFFLINE)).then(()=>self.skipWaiting()));
});
self.addEventListener("activate", event => {
  event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(key=>key.startsWith("studio-offline-")&&key!==CACHE).map(key=>caches.delete(key)))).then(()=>self.clients.claim()));
});
self.addEventListener("fetch", event => {
  if(event.request.mode!=="navigate" || event.request.method!=="GET")return;
  event.respondWith(fetch(event.request).catch(()=>caches.match(OFFLINE).then(page=>page||Response.error())));
});
