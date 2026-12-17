/* ط®ط¯ظ…ط© ط§ظ„ط¹ظ…ظ„ ط¯ظˆظ† ط§طھطµط§ظ„ â€” ط¬ط¯ظˆظ„ ط§ظ„ط­طµطµ */
const CACHE = "tt-v8";
const SHELL = [
  "./",
  "./index.html",
  "./manifest.webmanifest",
  "./icon-192.png",
  "./icon-512.png",
  "./apple-touch-icon.png"
];

self.addEventListener("install", (e) => {
  e.waitUntil(
    caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

/* ط§ظ„طµظپط­ط©: ط´ط¨ظƒط© ط£ظˆظ„ط§ظ‹ ط«ظ… ط§ظ„ظ†ط³ط®ط© ط§ظ„ظ…ط­ظپظˆط¸ط© */
self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  if (req.mode === "navigate" || req.url.endsWith("/index.html")) {
    e.respondWith(
      fetch(req)
        .then((r) => {
          const copy = r.clone();
          caches.open(CACHE).then((c) => c.put(req, copy));
          return r;
        })
        .catch(() => caches.match(req).then((r) => r || caches.match("./index.html")))
    );
    return;
  }
  e.respondWith(
    caches.match(req).then((hit) => hit || fetch(req).then((r) => {
      const copy = r.clone();
      caches.open(CACHE).then((c) => c.put(req, copy));
      return r;
    }).catch(() => hit))
  );
});
