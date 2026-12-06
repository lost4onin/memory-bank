// Today's part of the offline queue: send what is waiting, then say what is still waiting
// and show any answer the server refused, so its words can be copied before letting it go.
import { openOutboxOrNull } from "./idb.mjs";
import { flush, pending } from "./outbox.mjs";
import { sendAnswer } from "./send.mjs";

const root = document.getElementById("outbox");

function paragraph(className, text) {
  const p = document.createElement("p");
  p.className = className;
  p.textContent = text;
  return p;
}

function waitingNote(count) {
  const what = count === 1 ? "An answer is" : `${count} answers are`;
  const note = paragraph("notice", `${what} waiting on this phone. It goes to your archive as soon as you are back online.`);
  note.setAttribute("role", "status");
  return note;
}

function refusedCard(entry, letGo) {
  const card = document.createElement("div");
  card.className = "notice stack";
  card.append(paragraph("", `Not saved: ${entry.refused}`));
  const photo = entry.photo ? ", with a photo" : "";
  card.append(paragraph("", `Your answer to "${entry.question}"${photo}. Copy the words before you let it go.`));
  if (entry.text) {
    const words = document.createElement("textarea");
    words.className = "box-input";
    words.readOnly = true;
    words.rows = 4;
    words.value = entry.text;
    words.setAttribute("aria-label", "The words that were not saved");
    card.append(words);
  }
  const button = document.createElement("button");
  button.type = "button";
  button.className = "btn btn-secondary";
  button.textContent = "Let it go";
  button.addEventListener("click", () => letGo(entry.clientKey));
  card.append(button);
  return card;
}

async function show(store, owner) {
  const { waiting, refused } = await pending(store, owner);
  const letGo = async (clientKey) => {
    await store.delete(clientKey);
    await show(store, owner);
  };
  root.replaceChildren(...(waiting.length ? [waitingNote(waiting.length)] : []), ...refused.map((e) => refusedCard(e, letGo)));
  root.hidden = waiting.length + refused.length === 0;
}

async function start() {
  const store = await openOutboxOrNull();
  if (!store) return;
  const { owner, csrf } = root.dataset;
  const send = (body) => sendAnswer(window.fetch.bind(window), body, csrf);
  const round = async () => {
    if ((await flush(store, send, owner)) > 0) window.location.reload();
    else await show(store, owner);
  };
  window.addEventListener("online", round);
  await round();
}

if (root) start();
