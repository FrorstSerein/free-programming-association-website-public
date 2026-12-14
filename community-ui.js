export function statusMessage(element, message, error = false) {
  element.textContent = message;
  element.hidden = !message;
  element.classList.toggle("is-error", error);
  if (message) animateNavigation(element, "feedback");
}
