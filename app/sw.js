// 앱 화면은 캐시해서 빨리 열고, 글·사진 데이터는 항상 새로 받는다 (안 되면 캐시 사용).
// 앱 화면을 고치면 CACHE 이름을 바꾼다 → 설치된 앱이 새 버전을 받아 스스로 한 번 다시 열린다.
const CACHE = "kx-v11";
const SHELL = ["./", "index.html", "manifest.webmanifest", "icon-192.png", "icon-512.png", "apple-touch-icon.png"];
self.addEventListener("install", e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL.map(u => new Request(u, { cache: "reload" })))).then(() => self.skipWaiting())); });
self.addEventListener("activate", e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  const isData = url.pathname.includes("/data/");
  if (isData && !url.pathname.endsWith(".jpg")) {
    e.respondWith(fetch(e.request).then(r => { const c = r.clone(); caches.open(CACHE).then(x => x.put(e.request.url.split("?")[0], c)); return r; })
      .catch(() => caches.match(e.request.url.split("?")[0])));
    return;
  }
  e.respondWith(caches.match(e.request).then(hit => hit || fetch(e.request).then(r => {
    if (r.ok && (url.pathname.endsWith(".jpg") || SHELL.some(s => url.pathname.endsWith(s.replace("./", ""))))) { const c = r.clone(); caches.open(CACHE).then(x => x.put(e.request, c)); }
    return r;
  })));
});
