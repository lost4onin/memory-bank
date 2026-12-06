import assert from "node:assert/strict";
import { test } from "node:test";
import { entryFrom, flush, formFor, pending } from "../../memory_bank/static/outbox.mjs";

function memoryStore(entries = []) {
  const rows = new Map(entries.map((entry) => [entry.clientKey, entry]));
  return {
    rows,
    all: async () => [...rows.values()],
    put: async (entry) => void rows.set(entry.clientKey, entry),
    delete: async (key) => void rows.delete(key),
  };
}

function entry(clientKey, extra = {}) {
  return {
    clientKey,
    assignmentId: "7",
    text: `words ${clientKey}`,
    photo: null,
    owner: "ada",
    question: "What was your cat called?",
    queuedAt: Number(clientKey.replace(/\D/g, "")),
    refused: "",
    ...extra,
  };
}

function sender(outcomes) {
  const sent = [];
  const send = async (form) => {
    sent.push(form.get("client_key"));
    return outcomes.shift() ?? { outcome: "saved", reason: "" };
  };
  return { send, sent };
}

test("an entry is read off the answer form, an empty photo slot left out", () => {
  const form = new FormData();
  form.set("client_key", "k1");
  form.set("assignment_id", "7");
  form.set("text", "Biscuit");
  form.set("csrf_token", "never stored");
  form.set("photo", new Blob([]), "");
  const made = entryFrom(form, "ada", "Cat?", 5);
  assert.deepEqual(made, {
    clientKey: "k1", assignmentId: "7", text: "Biscuit", photo: null,
    owner: "ada", question: "Cat?", queuedAt: 5, refused: "",
  });
});

test("a photo goes into the entry and back out into the form", async () => {
  const form = new FormData();
  form.set("client_key", "k1");
  form.set("assignment_id", "7");
  form.set("photo", new Blob(["webp"], { type: "image/webp" }), "photo.webp");
  const back = formFor(entryFrom(form, "ada", "Cat?", 5));
  assert.equal(back.get("text"), "");
  assert.equal(await back.get("photo").text(), "webp");
  assert.equal(back.get("csrf_token"), null);
});

test("waiting answers go oldest first and leave once kept", async () => {
  const store = memoryStore([entry("k2"), entry("k1")]);
  const { send, sent } = sender([]);
  assert.equal(await flush(store, send, "ada"), 2);
  assert.deepEqual(sent, ["k1", "k2"]);
  assert.equal(store.rows.size, 0);
});

test("a refused answer stays, with the reason, and is not sent again", async () => {
  const store = memoryStore([entry("k1")]);
  await flush(store, sender([{ outcome: "refused", reason: "Day ended." }]).send, "ada");
  assert.equal(store.rows.get("k1").refused, "Day ended.");
  const { send, sent } = sender([]);
  assert.equal(await flush(store, send, "ada"), 0);
  assert.deepEqual(sent, []);
  const { refused, waiting } = await pending(store, "ada");
  assert.deepEqual([refused.length, waiting.length], [1, 0]);
});

test("a refusal without a reason still says something", async () => {
  const store = memoryStore([entry("k1")]);
  await flush(store, sender([{ outcome: "refused", reason: "" }]).send, "ada");
  assert.equal(store.rows.get("k1").refused, "The server would not keep it.");
});

test("no signal stops the round and keeps everything", async () => {
  for (const outcome of ["offline", "later"]) {
    const store = memoryStore([entry("k1"), entry("k2")]);
    const { send, sent } = sender([{ outcome, reason: "" }]);
    assert.equal(await flush(store, send, "ada"), 0);
    assert.deepEqual(sent, ["k1"]);
    assert.equal(store.rows.size, 2);
  }
});

test("another person's answers on a shared browser are never sent or shown", async () => {
  const store = memoryStore([entry("k1", { owner: "bob" }), entry("k2", { owner: "bob", refused: "No." })]);
  const { send, sent } = sender([]);
  assert.equal(await flush(store, send, "ada"), 0);
  assert.deepEqual(sent, []);
  assert.deepEqual(await pending(store, "ada"), { waiting: [], refused: [] });
  assert.equal(store.rows.size, 2);
});
