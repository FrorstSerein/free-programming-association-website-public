// The relative photo links also work when the dialog is unavailable.
function setupPhotoDialog(dialog) {
  const title = dialog.querySelector("#photo-title");
  const stage = dialog.querySelector(".photo-dialog-stage");
  const photo = dialog.querySelector(".dialog-photo");
  const note = dialog.querySelector("#photo-note");
  const original = dialog.querySelector(".dialog-original");
  const navigation = dialog.querySelector(".photo-dialog-navigation");
  const previous = navigation.querySelector(".photo-dialog-previous");
  const next = navigation.querySelector(".photo-dialog-next");
  const count = navigation.querySelector(".photo-dialog-count");
  const previewLinks = "a[data-photo-preview], a.record-photo, .archive-media a[href]";
  let opener;
  let links = [];
  let index = 0;
  let swipe;
  let openRevision = 0;

  document.querySelectorAll(previewLinks).forEach((link) => {
    link.setAttribute("aria-haspopup", "dialog");
  });

  function showPhoto(position) {
    const link = links[position];
    if (!link) return;
    index = position;
    const record = link.closest(".activity-card, .honors-panel, .archive-record, figure");
    const preview = link.querySelector("img") || record?.querySelector("img");
    title.textContent = link.dataset.photoTitle || record?.querySelector("h3, figcaption")?.textContent.trim() || preview?.alt || "照片";
    note.textContent = link.dataset.photoNote || record?.querySelector(".record-source")?.textContent.trim() || "";
    note.hidden = !note.textContent;
    photo.alt = preview?.alt || title.textContent;
    photo.src = link.href;
    original.href = link.href;
    navigation.hidden = links.length < 2;
    if (!navigation.hidden) {
      count.textContent = `${position + 1} / ${links.length}`;
      previous.setAttribute("aria-disabled", String(position === 0));
      next.setAttribute("aria-disabled", String(position === links.length - 1));
    }
  }

  document.addEventListener("click", (event) => {
    const link = event.target.closest(previewLinks);
    if (!link || event.defaultPrevented || !isPrimaryActivation(event)) {
      return;
    }

    const group = link.closest(".archive-media, .record-photos");
    links = group ? [...group.querySelectorAll(previewLinks)] : [link];
    showPhoto(links.indexOf(link));
    opener = link;
    swipe = undefined;
    openRevision++;
    dialog.showModal();
    event.preventDefault();
  });

  previous.addEventListener("click", () => showPhoto(index - 1));
  next.addEventListener("click", () => showPhoto(index + 1));

  dialog.addEventListener("keydown", (event) => {
    if (navigation.hidden || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      showPhoto(index + (event.key === "ArrowRight" ? 1 : -1));
    }
  });

  stage.addEventListener("pointerdown", (event) => {
    if (!event.isPrimary || event.pointerType === "mouse" || navigation.hidden) return;
    swipe = { id: event.pointerId, x: event.clientX, y: event.clientY };
  }, { passive: true });

  stage.addEventListener("pointerup", (event) => {
    if (swipe?.id !== event.pointerId) return;
    const dx = event.clientX - swipe.x;
    const dy = event.clientY - swipe.y;
    swipe = undefined;
    if (Math.abs(dx) >= 40 && Math.abs(dx) > 1.25 * Math.abs(dy)) {
      showPhoto(index + (dx < 0 ? 1 : -1));
    }
  }, { passive: true });

  stage.addEventListener("pointercancel", (event) => {
    if (swipe?.id === event.pointerId) swipe = undefined;
  });

  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) {
      dialog.close();
    }
  });

  dialog.addEventListener("close", async () => {
    if (dialog.open) {
      return;
    }
    const revision = openRevision;
    opener?.focus({ preventScroll: true });
    if (typeof dialog.getAnimations === "function") {
      const animations = dialog.getAnimations();
      await Promise.allSettled(animations.map((animation) => animation.finished));
    }
    if (revision === openRevision && !dialog.open) {
      photo.removeAttribute("src");
    }
  });
}

const photoDialog = document.querySelector(".photo-dialog");
if (typeof photoDialog?.showModal === "function") setupPhotoDialog(photoDialog);
