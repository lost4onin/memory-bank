import assert from "node:assert/strict";
import { test } from "node:test";
import { sendAnswer } from "../../memory_bank/static/send.mjs";

function replying(status, body) {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, init });
    return new Response(body === undefined ? null : JSON.stringify(body), { status });
  };
  return { fetchImpl, calls };
}

const refusal = (message) => ({ error: { kind: "conflict", message, request_id: "r1" } });

test("a kept answer is saved, sent with the token to the api", async () => {
  const { fetchImpl, calls } = replying(204);
  const body = new FormData();
  assert.deepEqual(await sendAnswer(fetchImpl, body, "tok"), { outcome: "saved", reason: "" });
  assert.equal(calls[0].url, "/api/answers");
  assert.equal(calls[0].init.method, "POST");
  assert.equal(calls[0].init.body, body);
  assert.equal(calls[0].init.headers["x-csrf-token"], "tok");
  assert.ok(calls[0].init.signal instanceof AbortSignal);
});

test("a refusal carries the server's reason", async () => {
  for (const status of [400, 409, 413, 422]) {
    const { fetchImpl } = replying(status, refusal("No."));
    assert.deepEqual(await sendAnswer(fetchImpl, new FormData(), "t"), { outcome: "refused", reason: "No." });
  }
});

test("sign-in, rate limits and server trouble are for later", async () => {
  for (const status of [401, 403, 429, 500, 503]) {
    const { fetchImpl } = replying(status, refusal("Wait."));
    assert.equal((await sendAnswer(fetchImpl, new FormData(), "t")).outcome, "later");
  }
});

test("a reply that is not the error shape still sorts, without a reason", async () => {
  const { fetchImpl } = replying(400, ["odd"]);
  assert.deepEqual(await sendAnswer(fetchImpl, new FormData(), "t"), { outcome: "refused", reason: "" });
});

test("no reply at all means offline", async () => {
  const fetchImpl = async () => {
    throw new TypeError("Failed to fetch");
  };
  assert.deepEqual(await sendAnswer(fetchImpl, new FormData(), "t"), { outcome: "offline", reason: "" });
});
