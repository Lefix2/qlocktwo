// Garde l'application sur le telephone : elle parle a l'horloge par Bluetooth et doit s'ouvrir meme sans Internet.
const CACHE = 'horloge';
const FILES = ['./', 'style.css', 'app.js', 'horloge.js', 'apercu.js', 'moteur.js', 'moteur.wasm', 'fuseaux.json', 'manifest.webmanifest', 'icone-192.png',
  '../fonts/D-DIN.woff2', '../fonts/D-DIN-Bold.woff2'];

addEventListener('install', (e) => {
  skipWaiting();
  e.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(FILES)));
});

addEventListener('activate', (e) => e.waitUntil(clients.claim()));

addEventListener('fetch', (e) => {
  if (e.request.method === 'GET' && e.request.url.startsWith(location.origin)) e.respondWith(answer(e.request));
});

async function answer(request) {                            // la version en ligne si elle repond vite, sinon la derniere gardee
  const cache = await caches.open(CACHE);
  try {
    const response = await fetch(request, { signal: AbortSignal.timeout(4000) });
    if (response.ok) cache.put(request, response.clone());
    return response;
  } catch {
    return (await cache.match(request, { ignoreSearch: true })) || Response.error();
  }
}
