// Enhanced Service Worker for Spotify Panel PWA
const CACHE_NAME = 'spotify-panel-static-v2';
// Cache ONLY static assets; avoid HTML and dynamic/personalized endpoints.
const urlsToCache = [
  '/static/css/Spotify/Spotify.css',
  '/static/css/Spotify/Spotify_player.css',
  '/static/js/Spotify/Spotify.js',
  '/static/js/Spotify/Spotify_player.js',
  '/static/img/main_visual.png'
];

// Install event - cache resources
self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => {
        console.log('[SW] Caching app shell');
        return cache.addAll(urlsToCache);
      })
  );
});

// Activate event - cleanup old caches
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((cacheNames) => {
      return Promise.all(
        cacheNames.map((cacheName) => {
          if (cacheName !== CACHE_NAME) {
            console.log('[SW] Deleting old cache:', cacheName);
            return caches.delete(cacheName);
          }
        })
      );
    })
  );
});

// Fetch event - serve from cache, fallback to network
self.addEventListener('fetch', (event) => {
  // Only handle GET
  if (event.request.method !== 'GET') return;

  const url = new URL(event.request.url);

  // Never cache HTML documents (avoid serving stale personalized pages)
  const accept = event.request.headers.get('Accept') || '';
  if (accept.includes('text/html')) return; // let the network handle

  // Do NOT cache Spotify API endpoints; always network
  if (url.pathname.startsWith('/spotify/')) return;

  // Cache-first for static assets under /static
  if (url.pathname.startsWith('/static/')) {
    event.respondWith(
      caches.match(event.request).then((cached) => {
        if (cached) return cached;
        return fetch(event.request).then((resp) => {
          if (!resp || resp.status !== 200) return resp;
          const copy = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(event.request, copy));
          return resp;
        }).catch(() => cached);
      })
    );
  }
});

// Background sync for offline actions (if supported)
self.addEventListener('sync', (event) => {
  if (event.tag === 'spotify-sync') {
    event.waitUntil(
      // Sync any pending Spotify actions when back online
      syncSpotifyActions()
    );
  }
});

async function syncSpotifyActions() {
  // Placeholder for syncing offline actions
  console.log('[SW] Syncing Spotify actions');
}

// Push notifications (if supported)
self.addEventListener('push', (event) => {
  if (event.data) {
    const data = event.data.json();
    const options = {
      body: data.body,
      icon: '/static/img/main_visual.png',
      badge: '/static/img/main_visual.png',
      vibrate: [100, 50, 100],
      data: {
        url: data.url || '/spotify/panel'
      }
    };
    
    event.waitUntil(
      self.registration.showNotification(data.title || 'Spotify', options)
    );
  }
});

// Handle notification clicks
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  
  event.waitUntil(
    clients.openWindow(event.notification.data.url || '/spotify/panel')
  );
});