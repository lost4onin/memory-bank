// Small pieces of the reminders switch that do not need a browser.

export const DENIED = "Notifications are blocked for this site. Allow them in your browser's site settings, then come back.";
export const UNSUPPORTED = "This browser cannot show reminders. On iPhone, open Cherish it from your Home Screen.";

export function keyBytes(base64url) {
  const base64 = base64url.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (base64url.length % 4)) % 4);
  return Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
}

export function subscriptionBody(subscription) {
  const { endpoint, keys } = subscription.toJSON();
  return { endpoint, keys: { p256dh: keys.p256dh, auth: keys.auth } };
}

// What the switch says and offers. `here`: this browser is subscribed; `elsewhere`: the
// account has a subscription somewhere. `offer` is "on", "off" or null for no button.
export function reminderState({ supported, permission, here, elsewhere }) {
  if (!supported) return { message: UNSUPPORTED, offer: null };
  if (permission === "denied") return { message: DENIED, offer: null };
  if (here) return { message: "Reminders are on for this browser.", offer: "off" };
  if (elsewhere) return { message: "Reminders go to another device of yours. Turn them on here too?", offer: "on" };
  return { message: "", offer: "on" };
}
