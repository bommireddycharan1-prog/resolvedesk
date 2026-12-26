/* ResolveDesk Service Worker — Background Web Push (VAPID) Alerts */
self.addEventListener("install", function () {
  self.skipWaiting();
});

self.addEventListener("activate", function (event) {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("push", function (event) {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (e) {
    data = { title: "ResolveDesk", body: event.data ? event.data.text() : "New portal update." };
  }

  const title = data.title || "ResolveDesk";
  const options = {
    body: data.body || "You have a new notification.",
    icon: data.icon || "/static/images/icon-192.png",
    badge: data.badge || "/static/images/icon-192.png",
    tag: data.tag || "resolvedesk-alert",
    renotify: true,
    vibrate: [150, 80, 150],
    data: { url: data.url || "/notifications/" },
  };

  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", function (event) {
  event.notification.close();
  const targetUrl = (event.notification.data && event.notification.data.url) || "/notifications/";

  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(function (clientList) {
      for (let i = 0; i < clientList.length; i++) {
        const client = clientList[i];
        if (client.url.includes(self.location.origin) && "focus" in client) {
          client.navigate(targetUrl);
          return client.focus();
        }
      }
      if (self.clients.openWindow) {
        return self.clients.openWindow(targetUrl);
      }
    })
  );
});
