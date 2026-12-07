import assert from "node:assert/strict";
import { test } from "node:test";

import { setBusy } from "../../memory_bank/static/busy.mjs";

function fakeButton(text) {
  const attributes = {};
  return {
    textContent: text,
    disabled: false,
    dataset: {},
    attributes,
    setAttribute: (name, value) => (attributes[name] = value),
  };
}

test("a busy button says so and cannot be pressed twice", () => {
  const button = fakeButton("Save to my archive");
  setBusy(button, true);
  assert.equal(button.textContent, "Saving…");
  assert.equal(button.disabled, true);
  assert.equal(button.attributes["aria-busy"], "true");
});

test("it gets its own words back afterwards", () => {
  const button = fakeButton("Save to my archive");
  setBusy(button, true);
  setBusy(button, false);
  assert.equal(button.textContent, "Save to my archive");
  assert.equal(button.disabled, false);
  assert.equal(button.attributes["aria-busy"], "false");
});

test("calling it idle twice changes nothing", () => {
  const button = fakeButton("Save to my archive");
  setBusy(button, false);
  assert.equal(button.textContent, "Save to my archive");
});
