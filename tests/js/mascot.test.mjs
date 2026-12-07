import assert from "node:assert/strict";
import { test } from "node:test";

import { hideIfBroken } from "../../memory_bank/static/mascot.mjs";

test("a mascot that will not decode is hidden", async () => {
  const img = { hidden: false, decode: () => Promise.reject(new Error("EncodingError")) };
  await hideIfBroken(img);
  assert.equal(img.hidden, true);
});

test("a mascot that decodes stays", async () => {
  const img = { hidden: false, decode: () => Promise.resolve() };
  await hideIfBroken(img);
  assert.equal(img.hidden, false);
});
