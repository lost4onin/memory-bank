// Today's draft, kept in this browser only, so a closed tab does not lose an answer.
// One draft at a time: opening another day's page forgets the others.

const PREFIX = "cherish-draft:";

export function restore(storage, key, current) {
  if (current.trim() !== "") return current;
  return storage.getItem(PREFIX + key) ?? "";
}

export function keep(storage, key, text) {
  if (text.trim() === "") storage.removeItem(PREFIX + key);
  else storage.setItem(PREFIX + key, text);
}

export function forget(storage, key) {
  storage.removeItem(PREFIX + key);
}

export function forgetOthers(storage, key) {
  const stale = [];
  for (let i = 0; i < storage.length; i += 1) {
    const name = storage.key(i);
    if (name !== null && name.startsWith(PREFIX) && name !== PREFIX + key) stale.push(name);
  }
  stale.forEach((name) => storage.removeItem(name));
}

export function counter(length, max) {
  return { text: `${length} / ${max}`, near: length >= max * 0.9 };
}
