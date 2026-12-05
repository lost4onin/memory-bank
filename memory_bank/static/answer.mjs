// The answer page: shrink a chosen photo before it is sent, and say by how much.
// Without this script (or where the browser cannot encode WebP) the photo goes as it is.
import { compress, formatSize } from "./compress.mjs";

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
