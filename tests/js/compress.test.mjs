import assert from "node:assert/strict";
import { test } from "node:test";

import { compress, fit, formatSize } from "../../memory_bank/static/compress.mjs";

// A fake canvas: the encoded size grows with pixels and quality, and every call is recorded.
function fakeImage(width, height, bytesPerPixel = 1) {
  const calls = [];
  return {
    width,
    height,
    calls,
    async encode(w, h, quality) {
      calls.push([w, h, quality]);
      return { size: Math.round(w * h * bytesPerPixel * quality), w, h, quality };
    },
  };
}

test("fit keeps the aspect ratio and never enlarges", () => {
  assert.deepEqual(fit(4000, 3000, 800), [800, 600]);
  assert.deepEqual(fit(300, 200, 800), [300, 200]);
  assert.deepEqual(fit(3000, 4000, 800), [600, 800]);
});

test("a small photo is encoded once at the first quality", async () => {
  const image = fakeImage(400, 300, 0.1);
  const out = await compress(image, 800, 120 * 1024);
  assert.deepEqual(image.calls, [[400, 300, 0.8]]);
  assert.equal(out.size, 9600);
});

test("quality steps down before the photo is scaled", async () => {
  const image = fakeImage(800, 600, 0.4);
  const out = await compress(image, 800, 100_000);
  assert.deepEqual(image.calls.map((c) => c[2]), [0.8, 0.7, 0.6, 0.5]);
  assert.equal(out.quality, 0.5);
  assert.ok(out.size <= 100_000);
});

test("then it scales down by 15% steps until it fits", async () => {
  const image = fakeImage(4000, 3000, 0.6);
  const out = await compress(image, 800, 100_000);
  assert.ok(out.size <= 100_000);
  assert.ok(out.w < 800);
  assert.ok(out.w >= 640);
});

test("at the floor it gives back the smallest attempt", async () => {
  const image = fakeImage(4000, 3000, 50);
  const out = await compress(image, 1280, 1_000);
  const sizes = image.calls.map(([w, h, q]) => Math.round(w * h * 50 * q));
  assert.equal(out.size, Math.min(...sizes));
  assert.equal(Math.max(...image.calls.map((c) => c[0])), 1280);
  assert.equal(Math.min(...image.calls.map((c) => c[0])), 640);
});

test("sizes read like a person would say them", () => {
  assert.equal(formatSize(4.2 * 1024 * 1024), "4.2 MB");
  assert.equal(formatSize(210 * 1024), "210 KB");
  assert.equal(formatSize(12), "1 KB");
});
