// The photo block on the answer page: show what was chosen, shrink it, let it be taken back.

import { formatSize } from "./compress.mjs";

// The little card with the thumbnail, the file name and the Remove button.
export function chosenCard({ box, image, name }, urls = URL) {
  let url = null;
  const clear = () => {
    if (url !== null) urls.revokeObjectURL(url);
    url = null;
    image.removeAttribute("src");
    box.hidden = true;
  };
  const show = (file) => {
    clear();
    url = urls.createObjectURL(file);
    image.src = url;
    name.textContent = file.name;
    box.hidden = false;
  };
  return { show, clear };
}

// `shrink(file)` resolves to a FileList holding the smaller photo, or null to send it as it is.
export function photoPicker({ input, status, card, shrink }) {
  const chosen = () => input.files?.[0];

  async function pick() {
    const file = chosen();
    status.textContent = "";
    card.clear();
    if (!file) return;
    if (file.size > Number(input.dataset.maxBytes)) {
      input.value = "";
      status.textContent = input.dataset.tooLarge;
      return;
    }
    card.show(file);
    status.textContent = "Shrinking the photo…";
    let smaller = null;
    try {
      smaller = await shrink(file);
    } catch {
      // a photo this browser cannot draw is still one the server may read
    }
    if (chosen() !== file) return; // removed or replaced while this one was shrinking
    if (smaller === null) {
      status.textContent = `${formatSize(file.size)}, sent as it is`;
      return;
    }
    input.files = smaller;
    status.textContent = `${formatSize(file.size)} to ${formatSize(smaller[0].size)}, location removed`;
  }

  function remove() {
    input.value = "";
    status.textContent = "Photo removed.";
    card.clear();
    input.focus();
  }

  return { pick, remove };
}
