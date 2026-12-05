/* Service Worker para Classic Apunte (PWA) */
// La versión de la caché se incrementa cuando cambia el HTML de la aplicación:
// así el navegador descarta la copia en caché de una versión anterior (que
// podía contener el bucle de peticiones 401) en lugar de seguir sirviéndola.
const CACHE_NAME = 'classic-apunte-v2';
const ASSETS_ESTATICOS = ['/', '/manifest.json'];

// Rutas de la API que nunca pasan por la caché: sus respuestas dependen del
// token y del estado real del servidor (un 401 debe llegar al frontend tal
// cual, sin quedar congelado). Se comparan por ruta y no por URL completa:
// "/empresas" (sin barra final) y "/estado" no estaban excluidos.
const RUTAS_API = ['/auth', '/hoja', '/empresas', '/terceros', '/ejercicios', '/estado'];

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
  let ruta = '';
  try { ruta = new URL(url).pathname; } catch (_) {}
  const esApi = RUTAS_API.some((r) => ruta === r || ruta.startsWith(r + '/'));
  if (event.request.method !== 'GET' || esApi) {
    return;
  }

  event.respondWith(
    fetch(event.request).catch(() => caches.match(event.request))
  );
});