// 打开过一次以后，没有网也能用：先用网上最新的，拿不到再用存着的
const ROOM = "opener", FILES = ["./", "icon.png"];
self.addEventListener("install", e => { self.skipWaiting(); e.waitUntil(caches.open(ROOM).then(room => room.addAll(FILES))); });
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", e => {
  if (e.request.method !== "GET" || new URL(e.request.url).origin !== location.origin) return;
  e.respondWith(fetch(e.request).then(answer => {
    if (answer.ok) { const copy = answer.clone(); e.waitUntil(caches.open(ROOM).then(room => room.put(e.request, copy))); }
    return answer;
  }).catch(() => caches.match(e.request, { ignoreSearch: true }).then(kept => kept || Response.error())));
});
