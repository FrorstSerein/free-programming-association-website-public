function setupGallery(gallery) {
  const stage = gallery.querySelector(".gallery-stage");
  const slides = [...gallery.querySelectorAll(".gallery-slide")];
  const images = slides.map((slide) => slide.querySelector("img"));
  const controls = gallery.querySelector(".gallery-controls");
  const selectors = gallery.querySelector(".gallery-pagination, .hero-gallery-pagination");
  const selectorButtons = [...selectors.querySelectorAll("button")];
  const previous = controls.querySelector(".gallery-previous");
  const next = controls.querySelector(".gallery-next");
  const caption = gallery.querySelector(".gallery-caption-title");
  const count = gallery.querySelector(".gallery-count");
  const announcement = gallery.querySelector(".gallery-announcement");
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const imageRequests = new Map();
  const decodedImages = new Set();
  const slideDelay = 2000; // Interval between the starts of successive slides.
  const destination = gallery.closest(".hero")?.querySelector(".slide-destination");
  const progress = destination && document.createElement("span");
  if (progress) progress.className = "slide-progress";
  const preloadDelay = 500;
  const transitionDuration = Number(gallery.dataset.transitionMs);
  const visibleThreshold = 0.2;
  const hoverTargets = destination
    ? [previous, next, selectors, destination, ...stage.querySelectorAll(".gallery-slide a[href]")]
    : [stage, selectors];
  let currentSlide = 0;
  let requestedSlide = 0;
  let stageVisible = false;
  let hoveredControl;
  let manualPending = false;
  let manualRevision = 0;
  let timerRevision = 0;
  let transition;
  let swipe;
  let suppressSwipeClick = false;
  let slideTimer;
  let progressAnimation;
  let preloadTimer;

  function loadImage(index, priority = "low") {
    const image = images[index];
    if (decodedImages.has(image)) return Promise.resolve(true);
    const pending = imageRequests.get(image);
    if (pending) {
      if (image.dataset.src && priority === "auto") {
        image.fetchPriority = priority;
      }
      return pending;
    }

    if (image.dataset.src && !image.hasAttribute("src")) {
      image.fetchPriority = priority;
      image.src = image.dataset.src;
    }
    const request = image.decode().then(() => {
      decodedImages.add(image);
      return true;
    }, () => {
      if (image.dataset.src) {
        image.removeAttribute("src");
      }
      return false;
    }).finally(() => imageRequests.delete(image));
    imageRequests.set(image, request);
    return request;
  }

  function canRotate() {
    const focus = document.activeElement;
    const keyboardFocused = (gallery.contains(focus) || focus === destination) && focus?.matches(":focus-visible");
    return stageVisible && !manualPending && !hoveredControl && !swipe &&
      !document.hidden && !reducedMotion.matches && !keyboardFocused;
  }

  async function updateTimer() {
    const revision = ++timerRevision;
    clearTimeout(slideTimer);
    clearTimeout(preloadTimer);
    progressAnimation?.cancel();
    progress?.remove();
    if (!canRotate()) {
      return;
    }

    await loadImage(currentSlide);
    if (revision !== timerRevision || !canRotate()) {
      return;
    }
    const nextSlide = (currentSlide + 1) % slides.length;
    const delay = slides[currentSlide].hasAttribute("data-carrying") ? 7200 : slideDelay;
    if (progress?.animate) {
      selectorButtons[currentSlide].append(progress);
      progressAnimation = progress.animate([{ transform: "scaleX(0)" }, { transform: "scaleX(1)" }], delay);
    }

    // Let the visible photo settle before fetching one upcoming photo.
    preloadTimer = setTimeout(() => {
      if (canRotate()) {
        loadImage(nextSlide);
      }
    }, preloadDelay);
    slideTimer = setTimeout(async () => {
      if (!canRotate()) {
        return;
      }
      const ready = await loadImage(nextSlide);
      if (revision !== timerRevision || !canRotate()) {
        return;
      }
      if (ready) showSlide(nextSlide, 1);
      updateTimer();
    }, delay);
  }

  function finishTransition() {
    if (!transition) return;
    const { outgoing, animations } = transition;
    transition = undefined;
    outgoing.classList.remove("is-leaving");
    animations.forEach((animation) => animation.cancel());
  }

  function showSlide(nextSlide, direction) {
    if (nextSlide === currentSlide) return;
    finishTransition();
    const outgoing = slides[currentSlide];
    const incoming = slides[nextSlide];
    if (outgoing.contains(document.activeElement)) {
      selectorButtons[nextSlide].focus({ preventScroll: true });
    }
    if (hoveredControl && outgoing.contains(hoveredControl)) hoveredControl = undefined;
    outgoing.inert = true;
    outgoing.classList.remove("is-current");
    outgoing.setAttribute("aria-hidden", "true");
    selectorButtons[currentSlide].setAttribute("aria-pressed", "false");
    requestedSlide = currentSlide = nextSlide;
    incoming.classList.add("is-current");
    incoming.removeAttribute("aria-hidden");
    incoming.inert = false;
    selectorButtons[currentSlide].setAttribute("aria-pressed", "true");
    caption.textContent = incoming.dataset.caption;
    count.textContent = [currentSlide + 1, slides.length].join(" / ");
    if (destination) {
      const link = incoming.querySelector("a[href]");
      destination.href = link?.href || "#about";
      destination.textContent = link ? incoming.dataset.action : "了解协会";
    }

    if (!stageVisible || document.hidden || reducedMotion.matches || !incoming.animate) return;
    outgoing.classList.add("is-leaving");
    const options = { duration: transitionDuration, easing: "cubic-bezier(.25, .65, .3, 1)", fill: "both" };
    const animations = [
      outgoing.animate([{ transform: "translateX(0)" }, { transform: `translateX(${-direction * 100}%)` }], options),
      incoming.animate([{ transform: `translateX(${direction * 100}%)` }, { transform: "translateX(0)" }], options)
    ];
    const finished = Promise.allSettled(animations.map((animation) => animation.finished)).then(() => {
      if (transition?.finished === finished) finishTransition();
    });
    transition = { outgoing, animations, finished };
  }

  async function selectSlide(index, direction) {
    const revision = ++manualRevision;
    const nextSlide = (index + slides.length) % slides.length;
    requestedSlide = nextSlide;
    manualPending = true;
    updateTimer();

    const ready = await loadImage(nextSlide, "auto");
    if (revision !== manualRevision) {
      return;
    }
    manualPending = false;
    if (ready) {
      showSlide(nextSlide, direction);
      announcement.textContent = `第 ${currentSlide + 1} 张，共 ${slides.length} 张。${caption.textContent}`;
    } else {
      requestedSlide = currentSlide;
      announcement.textContent = "照片加载失败，仍显示当前照片。";
    }
    updateTimer();
  }

  function step(direction) {
    selectSlide(requestedSlide + direction, direction);
  }

  previous.addEventListener("click", () => step(-1));
  next.addEventListener("click", () => step(1));
  selectorButtons.forEach((button, index) => button.addEventListener("click", () => {
    selectSlide(index, index < currentSlide ? -1 : 1);
  }));
  gallery.addEventListener("keydown", (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) {
      return;
    }
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      step(event.key === "ArrowRight" ? 1 : -1);
    }
  });

  controls.querySelectorAll(".gallery-edge").forEach((edge) => {
    edge.addEventListener("pointerenter", (event) => {
      if (event.pointerType === "mouse") edge.classList.add("is-pointer-near");
    });
    edge.addEventListener("pointerleave", (event) => {
      if (event.pointerType === "mouse") edge.classList.remove("is-pointer-near");
    });
  });
  hoverTargets.forEach((target) => {
    target.addEventListener("pointerenter", (event) => {
      if (event.pointerType !== "mouse") return;
      hoveredControl = target;
      updateTimer();
    });
    target.addEventListener("pointerleave", () => {
      if (hoveredControl !== target) return;
      hoveredControl = undefined;
      updateTimer();
    });
  });

  stage.addEventListener("pointerdown", (event) => {
    if (!event.isPrimary) return;
    suppressSwipeClick = false;
    if (event.pointerType === "mouse" || event.target.closest("button")) {
      return;
    }
    swipe = { id: event.pointerId, x: event.clientX, y: event.clientY };
    updateTimer();
  }, { passive: true });
  stage.addEventListener("pointerup", (event) => {
    if (swipe?.id !== event.pointerId) return;
    const dx = event.clientX - swipe.x;
    const dy = event.clientY - swipe.y;
    swipe = undefined;
    if (Math.abs(dx) >= 40 && Math.abs(dx) > 1.25 * Math.abs(dy)) {
      suppressSwipeClick = true;
      step(dx < 0 ? 1 : -1);
    } else {
      updateTimer();
    }
  }, { passive: true });
  stage.addEventListener("pointercancel", (event) => {
    if (swipe?.id !== event.pointerId) return;
    swipe = undefined;
    updateTimer();
  });

  stage.addEventListener("click", (event) => {
    if (suppressSwipeClick && event.detail && event.target.closest(".gallery-slide a[href]")) {
      event.preventDefault();
      suppressSwipeClick = false;
    }
  }, true);

  destination?.addEventListener("focus", updateTimer);
  destination?.addEventListener("blur", () => queueMicrotask(updateTimer));
  gallery.addEventListener("focusin", updateTimer);
  gallery.addEventListener("focusout", () => queueMicrotask(updateTimer));

  if ("IntersectionObserver" in window) {
    const observer = new IntersectionObserver(([entry]) => {
      const isVisible = entry.intersectionRatio >= visibleThreshold;
      if (isVisible === stageVisible) return;
      stageVisible = isVisible;
      if (!stageVisible) finishTransition();
      updateTimer();
    }, { threshold: visibleThreshold });
    observer.observe(stage);
  }

  function syncEnvironment() {
    if (document.hidden) swipe = undefined;
    if (document.hidden || reducedMotion.matches) finishTransition();
    updateTimer();
  }

  document.addEventListener("visibilitychange", syncEnvironment);
  reducedMotion.addEventListener("change", syncEnvironment);
  controls.hidden = count.hidden = selectors.hidden = false;
}

document.querySelectorAll("[data-gallery]").forEach(setupGallery);
