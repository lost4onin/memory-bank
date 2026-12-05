import assert from "node:assert/strict";
import { test } from "node:test";

import { counter, forget, forgetOthers, keep, restore } from "../../memory_bank/static/draft.mjs";

// The parts of the Web Storage API the module uses, backed by a Map.
function fakeStorage(entries = {}) {
  const map = new Map(Object.entries(entries));
  return {
    map,
    get length() {
      return map.size;
    },
    key: (i) => [...map.keys()][i] ?? null,
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
    removeItem: (k) => map.delete(k),
  };
}

test("a kept draft comes back into an empty box", () => {
  const storage = fakeStorage();
  keep(storage, "41", "Biscuit");
  assert.equal(restore(storage, "41", ""), "Biscuit");
  assert.equal(restore(storage, "42", ""), "");
});

test("text the server sent back wins over the draft", () => {
  const storage = fakeStorage({ "cherish-draft:41": "old" });
  assert.equal(restore(storage, "41", "fresh"), "fresh");
});

test("clearing the box or saving forgets the draft", () => {
  const storage = fakeStorage();
  keep(storage, "41", "Biscuit");
  keep(storage, "41", "   ");
  assert.equal(storage.map.size, 0);
  keep(storage, "41", "Biscuit");
  forget(storage, "41");
  assert.equal(storage.map.size, 0);
});

test("other days' drafts are forgotten, other apps' keys are left alone", () => {
  const storage = fakeStorage({ "cherish-draft:40": "a", "cherish-draft:41": "b", theme: "dark" });
  forgetOthers(storage, "41");
  assert.deepEqual([...storage.map.keys()].sort(), ["cherish-draft:41", "theme"]);
});

test("the counter warns in the last tenth", () => {
  assert.deepEqual(counter(12, 5000), { text: "12 / 5000", near: false });
  assert.equal(counter(4500, 5000).near, true);
});
