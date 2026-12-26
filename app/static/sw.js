/* ResolveDesk Service Worker — Background Web Push (VAPID) & Incoming Call Alerts */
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

  const isCall = Boolean(data.is_call);
  const title = data.title || "ResolveDesk";
  const options = {
    body: data.body || "You have a new notification.",
    icon: data.icon || "/static/images/icon-192.png",
    badge: data.badge || "/static/images/icon-192.png",
    tag: data.tag || "resolvedesk-alert",
    renotify: true,
    requireInteraction: isCall || Boolean(data.requireInteraction),
    vibrate: isCall ? [450, 180, 450, 180, 450] : [160, 80, 160],
    actions: Array.isArray(data.actions) ? data.actions : [],
    data: { url: data.url || "/notifications/", is_call: isCall },
  };

  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", function (event) {
  event.notification.close();
  if (event.action === "decline") {
    return;
  }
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
