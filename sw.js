// AIficant: uygulama dosyalarını önbelleğe alır, böylece internet olmadan da açılır.
const CACHE = 'aificant-v3';
const FILES = ['./', 'index.html', 'manifest.webmanifest', 'icon.svg', 'icon-192.png', 'icon-512.png', 'sesler/selam.mp3', 'sesler/dusun1.mp3', 'sesler/dusun2.mp3', 'sesler/dusun3.mp3', 'sesler/anlamadim.mp3', 'sesler/sorun.mp3', 'sesler/gorusuruz.mp3', 'sesler/dinliyorum.mp3', 'sesler/rica.mp3'];
self.addEventListener('install', e => e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES)).then(() => self.skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(
  caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin) return; // Ollama ve ses programı hiç önbelleğe alınmaz
  e.respondWith(fetch(e.request).then(r => {
    const kopya = r.clone(); caches.open(CACHE).then(c => c.put(e.request, kopya)); return r;
  }).catch(() => caches.match(e.request).then(r => r || caches.match('index.html'))));
});
