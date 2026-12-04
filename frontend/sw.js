/* Service Worker para Classic Apunte (PWA) */
const CACHE_NAME = 'classic-apunte-v1';
const ASSETS_ESTATICOS = ['/', '/manifest.json'];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(ASSETS_ESTATICOS))
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys.map((key) => {
          if (key !== CACHE_NAME) {
            return caches.delete(key);
          }
        })
      )
    )
  );
  self.clients.claim();
});

self.addEventListener('fetch', (event) => {
  // Las peticiones a la API nunca se congelan en caché para asegurar datos contables frescos
  const url = event.request.url;
  if (
    event.request.method !== 'GET' ||
    url.includes('/auth/') ||
    url.includes('/hoja/') ||
    url.includes('/empresas/') ||
    url.includes('/ejercicios/') ||
    url.includes('/terceros/')
  ) {
    return;
  }

  event.respondWith(
    fetch(event.request).catch(() => caches.match(event.request))
  );
});