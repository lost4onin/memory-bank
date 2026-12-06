// Answers saved while offline wait here, one per idempotency key, until the server takes
// them. The store is anything with all(), put(entry) and delete(clientKey): IndexedDB in
// the browser (idb.mjs), a Map in the tests. Entries belong to one signed-in user, so a
// shared browser never sends one person's answer under another's account.

const NOT_KEPT = "The server would not keep it.";

export function entryFrom(form, owner, question, queuedAt) {
  const photo = form.get("photo");
  return {
    clientKey: String(form.get("client_key")),
    assignmentId: String(form.get("assignment_id")),
    text: String(form.get("text") ?? ""),
    photo: photo instanceof Blob && photo.size > 0 ? photo : null,
    owner,
    question,
    queuedAt,
    refused: "",
  };
}

export function formFor(entry) {
  const form = new FormData();
  form.set("client_key", entry.clientKey);
  form.set("assignment_id", entry.assignmentId);
  form.set("text", entry.text);
  if (entry.photo) form.set("photo", entry.photo, "photo.webp");
  return form;
}

export async function pending(store, owner) {
  const mine = (await store.all()).filter((entry) => entry.owner === owner);
  mine.sort((a, b) => a.queuedAt - b.queuedAt);
  return {
    waiting: mine.filter((entry) => entry.refused === ""),
    refused: mine.filter((entry) => entry.refused !== ""),
  };
}

// Sends the owner's waiting answers, oldest first, and stops at the first one that has to
// wait (no signal, signed out, server busy). Returns how many the server kept.
export async function flush(store, send, owner) {
  let kept = 0;
  for (const entry of (await pending(store, owner)).waiting) {
    const result = await send(formFor(entry));
    if (result.outcome === "saved") {
      await store.delete(entry.clientKey);
      kept += 1;
    } else if (result.outcome === "refused") {
      await store.put({ ...entry, refused: result.reason || NOT_KEPT });
    } else {
      break;
    }
  }
  return kept;
}
