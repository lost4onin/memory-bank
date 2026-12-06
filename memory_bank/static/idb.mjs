// The outbox store on IndexedDB: one object store keyed by the answer's idempotency key.

const NAME = "cherish-outbox";
const STORE = "answers";

function done(request) {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

export async function openOutbox(indexedDB) {
  const opening = indexedDB.open(NAME, 1);
  opening.onupgradeneeded = () => opening.result.createObjectStore(STORE, { keyPath: "clientKey" });
  const db = await done(opening);
  const store = (mode) => db.transaction(STORE, mode).objectStore(STORE);
  return {
    all: () => done(store("readonly").getAll()),
    put: (entry) => done(store("readwrite").put(entry)),
    delete: (clientKey) => done(store("readwrite").delete(clientKey)),
  };
}

// Null when this browser has no IndexedDB or refuses it (some private modes).
export async function openOutboxOrNull() {
  try {
    return "indexedDB" in window ? await openOutbox(window.indexedDB) : null;
  } catch {
    return null;
  }
}
