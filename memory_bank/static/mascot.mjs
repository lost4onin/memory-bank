// A mascot that fails to load is hidden; its lines are real text and stay on the page.
export function hideIfBroken(img) {
  return img.decode().catch(() => {
    img.hidden = true;
  });
}

if (typeof document !== "undefined") {
  document.querySelectorAll("img.mascot").forEach(hideIfBroken);
}
