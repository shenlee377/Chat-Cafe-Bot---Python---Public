// Basic service worker for CafeBot PWA
// Strategy: precache core shell, runtime cache for API & images.
const CACHE_VERSION = 'v1.1.0'; // 2025-08 PWA update: cache bust and improvements
const CORE_CACHE = `core-${CACHE_VERSION}`;
const RUNTIME_CACHE = `runtime-${CACHE_VERSION}`;

const CORE_ASSETS = [
	'/',
	'/index',
	'/static/css/base.css',
	'/static/js/base.js',
	'/static/img/main_visual.png',
	'/manifest.webmanifest'
];

self.addEventListener('install', event => {
	event.waitUntil(
		caches.open(CORE_CACHE).then(cache => cache.addAll(CORE_ASSETS)).then(()=>self.skipWaiting())
	);
});

self.addEventListener('activate', event => {
	event.waitUntil(
		caches.keys().then(keys => Promise.all(keys.filter(k => ![CORE_CACHE,RUNTIME_CACHE].includes(k)).map(k => caches.delete(k)))).then(()=>self.clients.claim())
	);
});

async function safePut(cacheName, request, response){
	try {
	if(!response || !(response instanceof Response)) return;
	// Only cache same-origin/basic or CORS-ok responses; skip opaque to avoid mode mismatch later
	const type = response.type;
	const okToCache = (response.ok && (type === 'basic' || type === 'cors'));
	if(!okToCache) return;
		const clone = response.clone();
		const cache = await caches.open(cacheName);
		await cache.put(request, clone);
	} catch(e){
		// Swallow clone/put errors (e.g., body stream locked)
		// console.debug('[SW] safePut skip:', e);
	}
}

async function networkFirst(req){
	try {
		const res = await fetch(req);
		if(res && res.ok){ safePut(RUNTIME_CACHE, req, res); }
		return res;
	} catch(e){
		const cached = await caches.match(req);
		if(cached) return cached;
		throw e;
	}
}

async function staleWhileRevalidate(req){
	const cacheRes = await caches.match(req);
	const fetchPromise = fetch(req).then(res => { safePut(RUNTIME_CACHE, req, res); return res; }).catch(()=>cacheRes);
	return cacheRes || fetchPromise;
}

self.addEventListener('fetch', event => {
	const { request } = event;
	const url = new URL(request.url);
	// Ignore non-GET
	if(request.method !== 'GET') return;
	// Do not intercept cross-origin requests; let the browser handle CORS natively
	if(url.origin !== self.location.origin){ return; }
	// API: network first
	if(url.pathname.startsWith('/api/')){
		event.respondWith(networkFirst(request));
		return;
	}
	// Spotify dynamic JSON: bypass SW to avoid stale caches
	if(url.pathname.startsWith('/spotify/')){
		return; // Let browser handle normally (no intercept)
	}
	// Images & static: stale-while-revalidate
	if(url.pathname.startsWith('/static/')){
		event.respondWith(staleWhileRevalidate(request));
		return;
	}
	// HTML navigations: network falling back to cache
	if(request.mode === 'navigate'){
		event.respondWith((async()=>{
			try {
				const res = await fetch(request);
				if(res && (res.ok || res.type === 'opaqueredirect' || res.type === 'opaque')) safePut(RUNTIME_CACHE, request, res);
				return res;
			} catch(_){
				return (await caches.match('/index')) || (await caches.match('/'));
			}
		})());
		return;
	}
	// Default (same-origin only)
	event.respondWith(staleWhileRevalidate(request));
});

self.addEventListener('message', event => {
	if(event.data === 'SKIP_WAITING') self.skipWaiting();
});

