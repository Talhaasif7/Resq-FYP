/* ResQ service worker: Web Push display and offline app shell.
 * Push payloads are standard Web Push (VAPID), decrypted by the browser; no
 * private configuration is stored here. Only same-origin GET requests for the
 * page shell and hashed build assets are cached; API data is never cached here
 * (public alert/shelter snapshots are kept by the page itself). */
const CACHE = "resq-shell-v1";
const SHELL = "/index.html";

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(CACHE);
      try {
        await cache.add(new Request(SHELL, { cache: "reload" }));
      } catch {
        /* first install while offline: the shell is cached on the next visit */
      }
      await self.skipWaiting();
    })(),
  );
});

self.addEventListener("activate", (event) =>
  event.waitUntil(
    (async () => {
      for (const key of await caches.keys()) if (key !== CACHE) await caches.delete(key);
      await self.clients.claim();
    })(),
  ),
);

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (request.mode === "navigate") {
    // Network first so deployments apply immediately; the cached shell lets the
    // app open with its saved alerts and shelters when there is no connection.
    event.respondWith(
      (async () => {
        try {
          const response = await fetch(request);
          if (response.ok) {
            const cache = await caches.open(CACHE);
            await cache.put(SHELL, response.clone());
          }
          return response;
        } catch {
          return (await caches.match(SHELL)) || Response.error();
        }
      })(),
    );
    return;
  }
  // Vite build assets are content-hashed, so a cached copy never goes stale.
  if (url.pathname.startsWith("/assets/") || /^\/(favicon\.png|icon-\d+\.png|resq-language-bootstrap\.js|manifest\.webmanifest)$/.test(url.pathname)) {
    event.respondWith(
      (async () => {
        const cached = await caches.match(request);
        if (cached) return cached;
        const response = await fetch(request);
        if (response.ok && response.type === "basic") {
          const cache = await caches.open(CACHE);
          await cache.put(request, response.clone());
        }
        return response;
      })(),
    );
  }
});

self.addEventListener("push", (event) => {
  let payload;
  try { payload = event.data.json(); } catch { return; }
  const data = payload.data || payload;
  if (typeof data.title !== "string" || typeof data.event_id !== "string" ||
      typeof data.published_at !== "string" || Date.now() - Date.parse(data.published_at) > 120000 ||
      !Number.isFinite(Date.parse(data.published_at)) || Date.now() - Date.parse(data.published_at) < -30000) return;
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    // Foreground delivery already has a socket toast and optional local notification.
    if (windows.some((client) => client.visibilityState === "visible")) return;
    // Only same-origin paths may be opened ("//host" would leave the origin).
    const url = typeof data.url === "string" && /^\/(?!\/)[a-z0-9/_-]*$/i.test(data.url) ? data.url : "/dashboard";
    await self.registration.showNotification(data.title.slice(0,180), {
      body: typeof data.body === "string" ? data.body.slice(0,200) : "ResQ",
      tag: data.event_id.slice(0,128), data: { event_id: data.event_id.slice(0,128), url },
      requireInteraction: data.severity === "critical",
    });
  })());
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil((async () => {
    const target = (event.notification.data && event.notification.data.url) || "/dashboard";
    const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const open = windows.find((client) => new URL(client.url).pathname === target);
    if (open) return open.focus();
    return self.clients.openWindow(new URL(target, self.location.origin).href);
  })());
});
