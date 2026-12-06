// The reminders switch on Settings: subscribe this browser to web push, or let it go.
import { DENIED, keyBytes, reminderState, subscriptionBody } from "./push.mjs";

const root = document.getElementById("reminders");
const status = document.getElementById("reminders-status");
const toggle = document.getElementById("reminders-toggle");
const FAILED = "That did not work. Try again in a minute.";

function supported() {
  return "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

async function currentSubscription() {
  const registration = await navigator.serviceWorker.getRegistration("/");
  return registration ? registration.pushManager.getSubscription() : null;
}

async function tell(method, body) {
  const response = await fetch("/api/push/subscription", {
    method,
    headers: { "content-type": "application/json", "x-csrf-token": root.dataset.csrf },
    body: JSON.stringify(body),
    credentials: "same-origin",
    signal: AbortSignal.timeout(15000),
  });
  if (!response.ok) throw new Error(`push subscription ${response.status}`);
}

async function turnOn() {
  if ((await Notification.requestPermission()) !== "granted") return DENIED;
  await navigator.serviceWorker.register("/sw.js");
  const registration = await navigator.serviceWorker.ready;
  const subscription = await registration.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: keyBytes(root.dataset.key),
  });
  await tell("POST", subscriptionBody(subscription));
  return "";
}

async function turnOff() {
  const subscription = await currentSubscription();
  if (subscription) {
    await tell("DELETE", { endpoint: subscription.endpoint });
    await subscription.unsubscribe();
  }
  return "";
}

function show({ message, offer }) {
  status.textContent = message;
  status.hidden = message === "";
  toggle.hidden = offer === null;
  toggle.dataset.offer = offer ?? "";
  toggle.textContent = offer === "off" ? "Turn reminders off" : "Turn reminders on";
}

async function refresh(note = "") {
  const ok = supported();
  const state = reminderState({
    supported: ok,
    permission: ok ? Notification.permission : "default",
    here: ok && (await currentSubscription()) !== null,
    elsewhere: root.dataset.elsewhere === "yes",
  });
  show(note ? { ...state, message: note } : state);
}

if (root && status && toggle) {
  toggle.addEventListener("click", async () => {
    toggle.disabled = true;
    let note;
    try {
      note = toggle.dataset.offer === "off" ? await turnOff() : await turnOn();
    } catch {
      note = FAILED;
    }
    if (note === "") {
      window.location.reload(); // the server now knows; the page shows its view
      return;
    }
    toggle.disabled = false;
    await refresh(note);
  });
  refresh();
}
