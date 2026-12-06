// The service worker: shows the daily reminder and opens Today when it is tapped.
// It has no fetch handler, so it never caches or sees a page.

const FALLBACK = { title: "Cherish it", body: "Today's question is waiting." };

function message(data) {
  try {
    const sent = data ? data.json() : {};
    return {
      title: typeof sent.title === "string" ? sent.title : FALLBACK.title,
      body: typeof sent.body === "string" ? sent.body : FALLBACK.body,
    };
  } catch {
    return FALLBACK;
  }
}

self.addEventListener("push", (event) => {
  const { title, body } = message(event.data);
  event.waitUntil(self.registration.showNotification(title, { body, tag: "daily" }));
});

async function openToday() {
  const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  const today = windows.find((client) => new URL(client.url).pathname === "/today");
  return today ? today.focus() : self.clients.openWindow("/today");
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(openToday());
});
