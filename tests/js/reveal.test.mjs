import assert from "node:assert/strict";
import { test } from "node:test";

import { wireReveal } from "../../memory_bank/static/reveal.mjs";

function fakeDetails() {
  const classes = new Set();
  let onToggle = () => {};
  return {
    open: false,
    classList: { add: (c) => classes.add(c) },
    classes,
    addEventListener: (type, handler) => {
      assert.equal(type, "toggle");
      onToggle = handler;
    },
    toggle(open) {
      this.open = open;
      onToggle();
    },
  };
}

test("opening the card stamps the question in and focuses it", () => {
  const details = fakeDetails();
  let focused = 0;
  wireReveal(details, { focus: () => (focused += 1) });
  details.toggle(true);
  assert.ok(details.classes.has("revealed"));
  assert.equal(focused, 1);
});

test("closing the card leaves focus where it is", () => {
  const details = fakeDetails();
  let focused = 0;
  wireReveal(details, { focus: () => (focused += 1) });
  details.toggle(false);
  assert.equal(details.classes.size, 0);
  assert.equal(focused, 0);
});
