import assert from "node:assert/strict";
import { test } from "node:test";

const listeners = {};
const shown = [];
const opened = [];
let windows = [];

globalThis.self = {
  addEventListener: (type, listener) => (listeners[type] = listener),
  registration: { showNotification: async (title, options) => shown.push({ title, options }) },
  clients: {
    matchAll: async () => windows,
    openWindow: async (url) => opened.push(url),
  },
};
await import("../../memory_bank/static/sw.js");

async function fire(type, event) {
  let pending;
  listeners[type]({ ...event, waitUntil: (promise) => (pending = promise) });
  await pending;
}

const payload = (value) => ({ json: () => (typeof value === "string" ? JSON.parse(value) : value) });

test("a reminder shows the title and body it was sent", async () => {
  shown.length = 0;
  await fire("push", { data: payload({ title: "Psst", body: "A question waits." }) });
  assert.deepEqual(shown, [{ title: "Psst", options: { body: "A question waits.", tag: "daily" } }]);
});

test("an empty or broken payload still shows the plain reminder", async () => {
  shown.length = 0;
  await fire("push", { data: null });
  await fire("push", { data: payload("{not json") });
  await fire("push", { data: payload({ title: 7 }) });
  assert.deepEqual(shown.map((s) => [s.title, s.options.body]), Array(3).fill(["Cherish it", "Today's question is waiting."]));
});

test("tapping it focuses an open Today, or opens one", async () => {
  let focused = 0;
  let closed = 0;
  const notification = { close: () => (closed += 1) };
  windows = [{ url: "https://x.test/settings", focus: () => {} }, { url: "https://x.test/today", focus: () => (focused += 1) }];
  await fire("notificationclick", { notification });
  windows = [];
  await fire("notificationclick", { notification });
  assert.deepEqual([closed, focused, opened], [2, 1, ["/today"]]);
});
