import assert from "node:assert/strict";
import { test } from "node:test";
import { DENIED, UNSUPPORTED, keyBytes, reminderState, subscriptionBody } from "../../memory_bank/static/push.mjs";

test("a base64url key comes back as its bytes, padding or not", () => {
  const bytes = Uint8Array.from({ length: 65 }, (_, i) => (i * 37) % 256);
  const encoded = Buffer.from(bytes).toString("base64url");
  assert.ok(!encoded.includes("="));
  assert.deepEqual(keyBytes(encoded), bytes);
  assert.deepEqual(keyBytes("-_8"), Uint8Array.from([251, 255]));
});

test("only the endpoint and the two keys are sent", () => {
  const subscription = {
    toJSON: () => ({ endpoint: "https://fcm.googleapis.com/x", expirationTime: null, keys: { p256dh: "p", auth: "a", extra: "z" } }),
  };
  assert.deepEqual(subscriptionBody(subscription), { endpoint: "https://fcm.googleapis.com/x", keys: { p256dh: "p", auth: "a" } });
});

const base = { supported: true, permission: "default", here: false, elsewhere: false };

test("the switch offers what makes sense", () => {
  assert.deepEqual(reminderState(base), { message: "", offer: "on" });
  assert.equal(reminderState({ ...base, here: true, elsewhere: true }).offer, "off");
  const other = reminderState({ ...base, elsewhere: true });
  assert.equal(other.offer, "on");
  assert.match(other.message, /another device/);
});

test("blocked or unsupported browsers get an explanation and no button", () => {
  assert.deepEqual(reminderState({ ...base, permission: "denied", here: true }), { message: DENIED, offer: null });
  assert.deepEqual(reminderState({ ...base, supported: false }), { message: UNSUPPORTED, offer: null });
});
