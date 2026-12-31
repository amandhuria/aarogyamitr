const CACHE_NAME = 'aarogyamitr-v29';
const PRECACHE_ASSETS = [
  '/',
  '/index.html',
  '/privacy.html',
  '/styles.css',
  '/icons.js',
  '/i18n.js',
  '/native-health.js',
  '/app.js',
  '/phase_b.js',
  '/phase_c.js',
  '/phase_d.js',
  '/phase_e.js',
  '/phase_f.js',
  '/locales/en.json',
  '/locales/hi.json',
  '/audio/scripts.json',
  '/manifest.json',
  '/icons/icon-192.png',
  '/icons/icon-512.png',
  '/icons/apple-touch-icon.png'
];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE_NAME).then((c) => c.addAll(PRECACHE_ASSETS)));
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
  );
  self.clients.claim();
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.pathname.startsWith('/api/') || url.pathname === '/health') {
    event.respondWith(
      fetch(req).catch(() =>
        new Response(JSON.stringify({ offline: true, error: 'Offline' }), {
          status: 503,
          headers: { 'Content-Type': 'application/json' }
        })
      )
    );
    return;
  }
  // Network-first for app shell so deploys show up immediately; fall back to cache offline
  const isAppShell = url.pathname === '/' || /\.(html|js|css|json)$/.test(url.pathname);
  if (isAppShell) {
    event.respondWith(
      fetch(req).then((res) => {
        if (res && res.status === 200) {
          const copy = res.clone();
          caches.open(CACHE_NAME).then((c) => c.put(req, copy));
        }
        return res;
      }).catch(() => caches.match(req))
    );
    return;
  }
  event.respondWith(
    caches.match(req).then((cached) => {
      const net = fetch(req).then((res) => {
        if (res && res.status === 200) {
          const copy = res.clone();
          caches.open(CACHE_NAME).then((c) => c.put(req, copy));
        }
        return res;
      }).catch(() => cached);
      return cached || net;
    })
  );
});
