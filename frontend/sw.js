const CACHE_NAME = 'bontrack-v2';
const STATIC_ASSETS = [
  '/',
  '/index.html',
  '/js/app.js',
  '/js/camera.js',
  '/js/upload.js',
  '/js/pwa.js',
  '/manifest.json',
  '/icons/icon-192.png',
  '/icons/icon-512.png',
];

// ── Lifecycle ──────────────────────────────────────────────────────────────

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(STATIC_ASSETS))
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

// ── Fetch strategy ─────────────────────────────────────────────────────────

self.addEventListener('fetch', (event) => {
  const { request } = event;
  const url = new URL(request.url);

  // API calls: network-only, return structured offline error on failure
  if (url.pathname.startsWith('/api/')) {
    event.respondWith(
      fetch(request).catch(() =>
        new Response(JSON.stringify({ error: 'offline', offline: true }), {
          status: 503,
          headers: { 'Content-Type': 'application/json' },
        })
      )
    );
    return;
  }

  // Static assets: cache-first with background revalidation
  event.respondWith(
    caches.match(request).then((cached) => {
      const networkFetch = fetch(request).then((fresh) => {
        if (fresh.ok) {
          caches.open(CACHE_NAME).then((c) => c.put(request, fresh.clone()));
        }
        return fresh;
      }).catch(() => null);

      if (cached) {
        // Return cached immediately, update in background
        networkFetch.catch(() => {});
        return cached;
      }
      // No cache — wait for network
      return networkFetch.then((res) => res || Promise.reject(new Error('offline')));
    })
  );
});

// ── Background Sync ────────────────────────────────────────────────────────

self.addEventListener('sync', (event) => {
  if (event.tag === 'bontrack-upload-sync') {
    // Tell all open clients to process their IndexedDB queue
    event.waitUntil(
      self.clients
        .matchAll({ includeUncontrolled: true, type: 'window' })
        .then((clients) =>
          clients.forEach((c) => c.postMessage({ type: 'SYNC_READY' }))
        )
    );
  }
});
