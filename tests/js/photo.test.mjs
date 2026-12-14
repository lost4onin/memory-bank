import assert from "node:assert/strict";
import { test } from "node:test";
import { chosenCard, photoPicker } from "../../memory_bank/static/photo.mjs";

const MB = 1024 * 1024;

function fakeInput(...files) {
  return {
    files,
    focused: false,
    dataset: { maxBytes: String(10 * MB), tooLarge: "Too big." },
    set value(_) {
      this.files = [];
    },
    focus() {
      this.focused = true;
    },
  };
}

function setUp(input, shrink) {
  const shown = [];
  const card = { show: (file) => shown.push(file.name), clear: () => shown.push("-") };
  const status = { textContent: "" };
  return { status, shown, ...photoPicker({ input, status, card, shrink }) };
}

test("a chosen photo is shown, shrunk and swapped for the smaller one", async () => {
  const input = fakeInput({ name: "cat.jpg", size: 4 * MB });
  const small = [{ name: "photo.webp", size: 200 * 1024 }];
  const page = setUp(input, async () => small);
  await page.pick();
  assert.equal(input.files, small);
  assert.equal(page.status.textContent, "4.0 MB to 200 KB, location removed");
  assert.deepEqual(page.shown, ["-", "cat.jpg"]);
});

test("a photo that cannot get smaller, or be drawn, goes as it is", async () => {
  for (const shrink of [async () => null, async () => Promise.reject(new Error("decode"))]) {
    const file = { name: "cat.jpg", size: 2048 };
    const input = fakeInput(file);
    const page = setUp(input, shrink);
    await page.pick();
    assert.equal(input.files[0], file);
    assert.equal(page.status.textContent, "2 KB, sent as it is");
  }
});

test("a file over the limit is turned away with the reason", async () => {
  const input = fakeInput({ name: "wall.png", size: 11 * MB });
  const page = setUp(input, () => assert.fail("nothing to shrink"));
  await page.pick();
  assert.equal(input.files.length, 0);
  assert.equal(page.status.textContent, "Too big.");
});

test("a slow first photo never overwrites the second one", async () => {
  const input = fakeInput({ name: "first.jpg", size: MB });
  let finish;
  const page = setUp(input, () => new Promise((resolve) => (finish = resolve)));
  const first = page.pick();
  const second = [{ name: "second.jpg", size: MB }];
  input.files = second;
  finish([{ name: "photo.webp", size: 1024 }]);
  await first;
  assert.equal(input.files, second);
});

test("a photo removed while it shrinks stays removed", async () => {
  const input = fakeInput({ name: "cat.jpg", size: MB });
  let finish;
  const page = setUp(input, () => new Promise((resolve) => (finish = resolve)));
  const picking = page.pick();
  page.remove();
  finish([{ name: "photo.webp", size: 1024 }]);
  await picking;
  assert.equal(input.files.length, 0);
  assert.equal(page.status.textContent, "Photo removed.");
  assert.ok(input.focused);
});

test("the card lets go of each thumbnail it made", () => {
  const released = [];
  const urls = { createObjectURL: (file) => `blob:${file.name}`, revokeObjectURL: (url) => released.push(url) };
  const image = { src: "", removeAttribute: () => (image.src = "") };
  const box = { hidden: true };
  const name = { textContent: "" };
  const card = chosenCard({ box, image, name }, urls);
  card.show({ name: "a.jpg" });
  card.show({ name: "b.jpg" });
  assert.deepEqual([box.hidden, image.src, name.textContent], [false, "blob:b.jpg", "b.jpg"]);
  card.clear();
  assert.deepEqual([box.hidden, image.src, released], [true, "", ["blob:a.jpg", "blob:b.jpg"]]);
});
