// The answer page: keep a draft on this phone, count characters, shrink a chosen photo and
// save without leaving the page, so a failed save loses nothing. Without this script the
// form still posts as it is; the photo just goes unshrunk.
import { setBusy } from "./busy.mjs";
import { compress, formatSize } from "./compress.mjs";
import { counter, forget, forgetOthers, keep, restore } from "./draft.mjs";
import { openOutboxOrNull } from "./idb.mjs";
import { entryFrom } from "./outbox.mjs";
import { sendAnswer } from "./send.mjs";

const input = document.getElementById("photo");
const status = document.getElementById("photo-status");

function encode(bitmap, width, height, quality) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  canvas.getContext("2d").drawImage(bitmap, 0, 0, width, height);
  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("encode"))), "image/webp", quality);
  });
}

async function shrink() {
  const file = input.files && input.files[0];
  status.textContent = "";
  if (!file) return;
  if (file.size > Number(input.dataset.maxBytes)) {
    input.value = "";
    status.textContent = input.dataset.tooLarge;
    return;
  }
  status.textContent = "Shrinking the photo…";
  try {
    const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
    const image = { width: bitmap.width, height: bitmap.height, encode: (w, h, q) => encode(bitmap, w, h, q) };
    const blob = await compress(image, Number(input.dataset.longEdge), Number(input.dataset.targetBytes));
    bitmap.close();
    if (blob.type !== "image/webp" || blob.size >= file.size) {
      status.textContent = `${formatSize(file.size)}, sent as it is`;
      return;
    }
    const transfer = new DataTransfer();
    transfer.items.add(new File([blob], "photo.webp", { type: "image/webp" }));
    input.files = transfer.files;
    status.textContent = `${formatSize(file.size)} to ${formatSize(blob.size)}`;
  } catch {
    status.textContent = `${formatSize(file.size)}, sent as it is`;
  }
}

if (input && status && "createImageBitmap" in window && "DataTransfer" in window) {
  input.addEventListener("change", shrink);
}

function localStorageOrNull() {
  try {
    return window.localStorage;
  } catch {
    return null; // private mode or storage switched off: no draft, nothing else changes
  }
}

const box = document.getElementById("text");
const count = document.getElementById("text-count");

if (box && count) {
  const storage = localStorageOrNull();
  const key = box.dataset.draftKey;
  if (storage) {
    forgetOthers(storage, key);
    box.value = restore(storage, key, box.value);
  }
  const update = () => {
    const shown = counter(box.value.length, box.maxLength);
    count.textContent = shown.text;
    count.classList.toggle("near", shown.near);
    if (storage) keep(storage, key, box.value);
  };
  box.addEventListener("input", update);
  update();
  box.form.addEventListener("submit", (event) => {
    event.preventDefault();
    save(box.form, storage, key);
  });
}

const OFFLINE = "Could not reach the server. Your words are kept on this phone; save again once you are online.";
const LATER = "Not saved yet. Try again in a minute.";
const QUEUED = "Kept on this phone for now. It goes to your archive by itself once you are back online.";

function showError(form, message) {
  let error = document.getElementById("error");
  if (!error) {
    error = document.createElement("p");
    error.id = "error";
    error.className = "notice";
    error.setAttribute("role", "alert");
    form.querySelector("button[type=submit]").before(error);
  }
  error.textContent = message;
}

async function save(form, storage, key) {
  const button = form.querySelector("button[type=submit]");
  setBusy(button, true);
  const token = form.elements.namedItem("csrf_token").value;
  const result = await sendAnswer(window.fetch.bind(window), new FormData(form), token);
  if (result.outcome === "saved") {
    if (storage) forget(storage, key);
    window.location.assign("/today#answered");
    return;
  }
  if (result.outcome !== "refused" && (await queue(form))) {
    if (storage) forget(storage, key);
    setBusy(button, false);
    button.disabled = true;
    showError(form, QUEUED);
    window.addEventListener("online", () => window.location.assign("/today"));
    return;
  }
  setBusy(button, false);
  if (result.outcome === "offline") showError(form, OFFLINE);
  else showError(form, result.reason || LATER);
}

// Puts the answer in this phone's outbox; Today sends it once there is a signal.
async function queue(form) {
  const store = await openOutboxOrNull();
  if (!store) return false;
  const question = document.querySelector(".question")?.textContent ?? "";
  await store.put(entryFrom(new FormData(form), form.dataset.owner, question, Date.now()));
  return true;
}
