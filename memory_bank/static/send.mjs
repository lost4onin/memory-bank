// Sends one answer to /api/answers and sorts the reply into what the page should do next:
// "saved", "refused" (the server read it and said no, with its reason), "later" (signed out,
// rate limited, server trouble) or "offline" (no reply at all, or none within the timeout).

const TIMEOUT_MS = 15000;
const REFUSED = new Set([400, 409, 413, 422]);

async function reasonOf(response) {
  try {
    const body = await response.json();
    return typeof body?.error?.message === "string" ? body.error.message : "";
  } catch {
    return "";
  }
}

export async function sendAnswer(fetchImpl, body, csrfToken) {
  let response;
  try {
    response = await fetchImpl("/api/answers", {
      method: "POST",
      body,
      headers: { "x-csrf-token": csrfToken },
      credentials: "same-origin",
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch {
    return { outcome: "offline", reason: "" };
  }
  if (response.ok) return { outcome: "saved", reason: "" };
  const reason = await reasonOf(response);
  return { outcome: REFUSED.has(response.status) ? "refused" : "later", reason };
}
