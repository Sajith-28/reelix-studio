/* REELIX: shows "your video is ready" and brings its tab to the front when clicked. It keeps no copies of the site. */
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  event.waitUntil((async () => {
    const pages = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    const page = pages.find((p) => p.url === event.notification.data?.page) || pages[0];
    if (page) await page.focus();
    else await self.clients.openWindow('/studio');
  })());
});
