// The answer page: keep a draft on this phone, count characters, and shrink a chosen photo
// before it is sent. Without this script the form still works; the photo just goes as it is.
import { compress, formatSize } from "./compress.mjs";
import { counter, forget, forgetOthers, keep, restore } from "./draft.mjs";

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
  if (storage) box.form.addEventListener("submit", () => forget(storage, key));
}
