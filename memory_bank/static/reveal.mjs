// Today's sealed card: when it opens, stamp the question in and move focus to it.
// A card that is already open on load (answered, skipped) gets no animation.
export function wireReveal(details, question) {
  details.addEventListener("toggle", () => {
    if (!details.open) return;
    details.classList.add("revealed");
    question.focus();
  });
}

if (typeof document !== "undefined") {
  const details = document.querySelector(".sealed");
  const question = document.getElementById("question");
  if (details && question) wireReveal(details, question);
}
