function isPrimaryActivation(event) {
  return event.button === 0 && !event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey;
}

const navigationMotion = window.matchMedia("(prefers-reduced-motion: no-preference)");
const navigationAnimations = new Map();
const navigationEffects = {
  press: {
    duration: 185,
    frames: [{ opacity: .72, transform: "translateY(2px) scale(.95)" }, { opacity: 1, transform: "none" }]
  },
  inlinePress: {
    duration: 185,
    frames: [{ opacity: .55 }, { opacity: 1 }]
  },
  arrival: {
    duration: 340,
    frames: [{ opacity: .68, translate: "0 10px" }, { opacity: 1, translate: "none" }]
  },
  destination: {
    duration: 390,
    frames: [{ opacity: .55, transform: "translateY(13px)" }, { opacity: 1, transform: "none" }]
  },
  feedback: {
    duration: 310,
    frames: [{ opacity: .54, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }]
  }
};

function animateNavigation(element, effect = "destination") {
  if (!navigationMotion.matches || !element?.animate || document.hidden) return;
  const { frames, duration } = navigationEffects[effect];
  navigationAnimations.get(element)?.cancel();
  const animation = element.animate(frames, { duration, easing: "ease-out" });
  navigationAnimations.set(element, animation);
  const release = () => {
    if (navigationAnimations.get(element) === animation) navigationAnimations.delete(element);
  };
  animation.finished.then(release, release);
  return animation;
}

function animateDestinationSweep(region, marker) {
  if (!navigationMotion.matches || document.hidden || !region.animate) return;

  const inset = 5;
  const regionWidth = region.clientWidth;
  const regionHeight = region.clientHeight;
  if (!regionWidth || !regionHeight) return;

  const track = document.createElement("span");
  track.className = "destination-sweep";
  track.setAttribute("aria-hidden", "true");
  const needsPosition = getComputedStyle(region).position === "static";
  if (needsPosition) region.classList.add("destination-sweep-anchor");
  region.append(track);

  const width = track.clientWidth - 2 * inset;
  const height = track.clientHeight - 2 * inset;
  const referenceWidth = marker.getBoundingClientRect().width || regionWidth;
  const tailLength = Math.max(48, Math.min(192, referenceWidth * .22));
  const perimeter = 2 * (width + height);
  const duration = 2000;
  const travelTime = duration - 200;
  const speed = perimeter / travelTime;

  const sides = [
    { x: inset, y: inset, angle: 0, length: width },
    { x: inset + width, y: inset, angle: 90, length: height },
    { x: inset + width, y: inset + height, angle: 180, length: width },
    { x: inset, y: inset + height, angle: 270, length: height }
  ];
  const cornerFrames = [];
  const parts = [];
  let distance = 0;

  for (const { x, y, angle, length } of sides) {
    cornerFrames.push({ transform: `translate(${x}px, ${y}px)`, offset: distance / perimeter });
    const side = document.createElement("span");
    const edge = document.createElement("span");
    const tail = document.createElement("span");
    side.className = "destination-sweep-side";
    edge.className = "destination-sweep-edge";
    tail.className = "destination-sweep-tail";
    side.style.left = `${x}px`;
    side.style.top = `${y}px`;
    side.style.width = `${length}px`;
    side.style.transform = `translateY(-50%) rotate(${angle}deg)`;
    tail.style.width = `${tailLength}px`;
    side.append(edge, tail);
    track.append(side);

    const delay = distance / speed;
    parts.push(edge.animate([{ scale: "0 1" }, { scale: "1 1" }], {
      delay, duration: length / speed, easing: "linear", fill: "both"
    }));
    parts.push(tail.animate([
      { transform: `translateX(-${tailLength}px)` },
      { transform: `translateX(${length}px)` }
    ], { delay, duration: (length + tailLength) / speed, easing: "linear", fill: "both" }));
    distance += length;
  }

  const head = document.createElement("span");
  head.className = "destination-sweep-head";
  track.append(head);
  cornerFrames.push({ ...cornerFrames[0], offset: 1 });
  parts.push(head.animate(cornerFrames, { duration: travelTime, easing: "linear", fill: "both" }));

  const animation = track.animate([
    { opacity: 1 },
    { opacity: 1, offset: travelTime / duration },
    { opacity: 0 }
  ], { duration, easing: "linear", fill: "both" });

  const resize = typeof ResizeObserver === "function" ? new ResizeObserver(() => {
    if (region.clientWidth !== regionWidth || region.clientHeight !== regionHeight) {
      animation.cancel();
    }
  }) : null;
  resize?.observe(region);

  const release = () => {
    resize?.disconnect();
    parts.forEach((part) => part.cancel());
    track.remove();
    if (needsPosition) region.classList.remove("destination-sweep-anchor");
  };
  animation.finished.then(release, release);
  return animation;
}

function fragmentDestination(hash = location.hash) {
  if (!hash) return null;
  try {
    return document.getElementById(decodeURIComponent(hash.slice(1)));
  } catch {
    return null;
  }
}

let pendingDestination;
let destinationObserver;
let destinationFrame;
let destinationSurface;
let currentDestinationAnimation;

function clearDestination() {
  pendingDestination = undefined;
  destinationObserver?.disconnect();
  destinationObserver = undefined;
  cancelAnimationFrame(destinationFrame);
  destinationFrame = undefined;
}

function cancelDestination() {
  clearDestination();
  currentDestinationAnimation?.cancel();
  currentDestinationAnimation = destinationSurface = undefined;
}

function queueNavigationDestination(destination) {
  cancelDestination();
  if (!destination || !navigationMotion.matches) return;

  const region = destination.closest(".archive-record") || destination;
  const section = region.matches("main") ? (region.querySelector(":scope > section") || region) : region;
  const area = section.querySelector(":scope > .shell") || section;
  const marker = area.querySelector(".section-heading, h1, h2, h3, summary") || area;
  pendingDestination = destination;
  destinationSurface = marker;

  function play() {
    clearDestination();
    // The member editor can mount its heading after the first fragment lookup.
    const heading = marker.matches(".editor-form") ? marker.querySelector("h3") || marker : marker;
    const surface = area.matches("details:not([open])") ? heading : area;
    heading.classList.remove("is-revealing");
    destinationSurface = heading;
    const animation = animateDestinationSweep(surface, heading);
    currentDestinationAnimation = animation;
    const release = () => {
      if (currentDestinationAnimation !== animation) return;
      currentDestinationAnimation = destinationSurface = undefined;
    };
    if (animation) animation.finished.then(release, release);
    else release();
  }

  if (!("IntersectionObserver" in window)) {
    destinationFrame = requestAnimationFrame(play);
    return;
  }
  const headerHeight = document.querySelector(".site-header")?.offsetHeight || 0;
  const observer = new IntersectionObserver(([entry]) => {
    if (destinationObserver === observer && entry.intersectionRatio >= .18) play();
  }, { rootMargin: `-${headerHeight}px 0px -8px`, threshold: .18 });
  destinationObserver = observer;
  observer.observe(marker);
}

function setupNavigationMotion() {
  const main = document.querySelector("main");
  let arrivalHandled = false;
  let arrivalFrame;

  function cancelEffects() {
    cancelDestination();
    navigationAnimations.forEach((animation) => animation.cancel());
    navigationAnimations.clear();
  }

  navigationMotion.addEventListener("change", () => {
    if (navigationMotion.matches) return;
    const target = pendingDestination || (currentDestinationAnimation && fragmentDestination());
    cancelEffects();
    if (target && !target.closest("[hidden]")) target.scrollIntoView({ behavior: "instant" });
  });

  function reveal(hasNativeTransition) {
    if (arrivalHandled) return;
    arrivalHandled = true;
    if (!hasNativeTransition) animateNavigation(main, "arrival");
  }

  window.addEventListener("pagereveal", (event) => reveal(Boolean(event.viewTransition)));
  window.addEventListener("pageshow", () => {
    // The first pagereveal can precede this deferred script. Wait until the
    // next frame and check for an already-playing native transition.
    arrivalFrame = requestAnimationFrame(() => {
      if (arrivalHandled) return;
      reveal(document.getAnimations?.().some(({ animationName }) =>
        animationName === "site-page-in" || animationName === "exhibit-in"));
    });
  });
  window.addEventListener("pagehide", () => {
    cancelAnimationFrame(arrivalFrame);
    cancelEffects();
    arrivalHandled = false;
  });

  queueNavigationDestination(fragmentDestination());
  window.addEventListener("hashchange", () => queueNavigationDestination(fragmentDestination()));
  document.addEventListener("click", (event) => {
    if (event.defaultPrevented || !isPrimaryActivation(event)) return;
    const control = event.target.closest("a[href], button, summary");
    if (!control || control.matches("[disabled], [aria-disabled='true']")) return;
    if (!control.matches("a")) {
      if (!control.closest("[data-gallery]")) animateNavigation(control, "press");
      return;
    }
    if (control.hasAttribute("download") || (control.target && control.target !== "_self")) return;
    const destination = new URL(control.href);
    const inSite = destination.origin === location.origin &&
      /\/(?:index|about|activities|competitions|honors|archive|featured|member|admin|login|red-culture|agi)\.html$|^\/$/.test(destination.pathname);
    if (!inSite && destination.hostname !== "vjudge.net") return;
    animateNavigation(control, getComputedStyle(control).display === "inline" ? "inlinePress" : "press");
    if (inSite && destination.hash && destination.href === location.href) {
      // An already-selected fragment has no hashchange event.
      queueNavigationDestination(fragmentDestination());
    }
  }, true);
}

function setupSiteHeader(photoHeader) {
  const cover = document.querySelector(".home-page .hero");
  const copy = cover?.querySelector(".hero-copy");
  const controls = cover?.querySelector(".hero-gallery-footer");
  let frame = 0;

  function update() {
    frame = 0;
    if (!cover) {
      photoHeader.classList.toggle("is-scrolled", window.scrollY > 24);
      return;
    }

    // End the transparent state just before the carousel controls reach the header.
    const height = photoHeader.offsetHeight;
    const solid = controls.getBoundingClientRect().top <= height + 12;
    const copyRect = copy.getBoundingClientRect();
    const overlap = Math.min(copyRect.height, Math.max(0, height - copyRect.top));
    photoHeader.classList.toggle("is-scrolled", solid);
    if (cover.style.getPropertyValue("--header-overlap") !== height + "px") {
      cover.style.setProperty("--header-overlap", height + "px");
    }
    // Let the photograph show through the navigation without overlapping headings.
    copy.style.maskImage = overlap
      ? `linear-gradient(transparent ${overlap}px, black ${overlap + 16}px)` : "";
  }

  function scheduleUpdate() {
    if (!frame) frame = requestAnimationFrame(update);
  }

  update();
  photoHeader.classList.add("has-scroll-state");
  // Commit the initial colors together before enabling the scroll transition.
  requestAnimationFrame(() => requestAnimationFrame(() => {
    photoHeader.classList.add("has-scroll-transition");
  }));
  window.addEventListener("scroll", scheduleUpdate, { passive: true });
  window.addEventListener("resize", scheduleUpdate);
  window.addEventListener("pageshow", scheduleUpdate);
  if (cover && "ResizeObserver" in window) new ResizeObserver(scheduleUpdate).observe(photoHeader);
}

const narrowNavigation = window.matchMedia("(max-width: 980px)");

function setupCompactMenu(header, nav, closeSubmenu) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "compact-menu-toggle";
  button.textContent = "菜单";
  const menu = document.createElement("div");
  menu.id = "site-menu";
  menu.className = "compact-menu";
  button.setAttribute("aria-controls", menu.id);
  nav.before(button, menu);
  menu.append(nav, header.querySelector(".header-actions"));

  function setOpen(expand, restoreFocus = false) {
    const compact = narrowNavigation.matches;
    const open = compact && expand;
    if (!open) closeSubmenu();
    header.classList.toggle("menu-open", open);
    button.hidden = !compact;
    button.setAttribute("aria-expanded", String(open));
    button.textContent = open ? "关闭" : "菜单";
    menu.hidden = compact && !open;
    if (restoreFocus && compact) button.focus({ preventScroll: true });
  }
  button.addEventListener("click", () => setOpen(menu.hidden));
  menu.addEventListener("click", (event) => {
    if (narrowNavigation.matches && event.target.closest("a")) setOpen(false);
  });
  document.addEventListener("pointerdown", (event) => {
    if (header.classList.contains("menu-open") && !header.contains(event.target)) setOpen(false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !event.defaultPrevented && header.classList.contains("menu-open")) {
      event.preventDefault();
      setOpen(false, true);
    }
  });
  header.addEventListener("focusout", (event) => {
    if (event.relatedTarget && !header.contains(event.relatedTarget) && header.classList.contains("menu-open")) {
      setOpen(false);
    }
  });
  narrowNavigation.addEventListener("change", () => setOpen(false, menu.contains(document.activeElement)));
  window.addEventListener("pagehide", () => setOpen(false));
  setOpen(false);
}

// Primary destinations remain ordinary links even without the disclosure controls.
const navigationMenus = [
  ["association", "about.html", [
    ["协会介绍", "about.html#about-detail", "book"],
    ["成员总览", "index.html#members", "members"],
    ["加入协会", "about.html#join-detail", "join"],
  ]],
  ["activities", "activities.html", [
    ["活动记录", "activities.html#activities-detail", "calendar"],
    ["现场图集", "activities.html#activity-photos", "photo"],
  ]],
  ["competitions", "competitions.html", [
    ["赛事报名", "competitions.html#competition-signup", "calendar"],
    ["历届赛事", "competitions.html#competition-history", "trophy"],
    ["训练题单", "https://vjudge.net/", "code"],
  ]],
  ["projects", "about.html#projects", [
    ["AGI 探索", "agi.html", "chip"],
    ["会员作品", "member.html#works", "folder"],
  ]],
  ["community", "member.html#forum", [
    ["会员论坛", "member.html#forum", "chat"],
    ["会员精选", "featured.html", "star"],
    ["训练成就", "member.html#training", "trophy"],
    ["资料分享", "member.html#resources", "folder"],
  ]],
];

const menuIcons = {
  home: "m3 10 9-7 9 7v11h-6v-7H9v7H3z",
  user: "M20 21v-2a5 5 0 0 0-5-5H9a5 5 0 0 0-5 5v2M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
  spark: "M10 3Q10 11 2 12Q10 13 10 21Q11 13 19 12Q11 11 10 3M19 2v6M16 5h6",
  admin: "M12 3 3.5 6v5c0 5 3.8 8.4 8.5 11 4.7-2.6 8.5-6 8.5-11V6L12 3Z M8.5 12l2.4 2.4 4.8-5",
  book: "M12 6C9 4 6 4 2 5v14c4-1 7-1 10 1 3-2 6-2 10-1V5c-4-1-7-1-10 1v14",
  members: "M3 20v-2a5 5 0 0 1 5-5h3a5 5 0 0 1 5 5v2M13 7a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0M16 4a3 3 0 0 1 0 6M18 13q4 1 4 6",
  join: "M2 20v-2a5 5 0 0 1 5-5h3a5 5 0 0 1 5 5v2M12 7a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0M16 10h6M19 7v6",
  calendar: "M3 5h18v16H3z M7 3v4 M17 3v4 M3 10h18 M7 14h3 M14 14h3 M7 17h3",
  photo: "M3 4h18v16H3z M3 17l5-5 4 4 4-5 5 6 M14 9a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0",
  trophy: "M6 3h12v5a6 6 0 0 1-12 0z M6 5H2v2q0 5 6 5 M18 5h4v2q0 5-6 5 M12 14v6 M7 21h10",
  code: "m7 7-5 5 5 5 M17 7l5 5-5 5 M14 3l-4 18",
  stack: "M2 7l10-5 10 5-10 5Z M2 12l10 5 10-5 M2 17l10 5 10-5",
  chip: "M5 5h14v14H5z M9 9h6v6H9z M9 2v3 M15 2v3 M9 19v3 M15 19v3 M2 9h3 M2 15h3 M19 9h3 M19 15h3",
  folder: "M21 11V8a2 2 0 0 0-2-2h-7l-2-2H4a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h14a2 2 0 0 0 2-1.6L22 11H6l-2 8",
  chat: "M7 15l-4 4V6a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2z M21 9v12l-4-3h-6 M7 8h6 M7 11h3",
  star: "m12 2 3.04 6.26 6.96.96-5 4.84 1.17 6.94L12 17.72 5.83 21 7 14.06 2 9.22 8.96 8.26Z",
};

function siteIcon(icon) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", menuIcons[icon]);
  svg.append(path);
  return svg;
}

function menuLink([label, href, icon]) {
  const link = document.createElement("a");
  link.href = href;
  link.append(siteIcon(icon), label);
  return link;
}

function setupMobileNavigation() {
  if (!document.body.matches(".home-page, .archive-page, .member-page")) return;
  const bar = document.createElement("nav");
  bar.className = "mobile-navigation";
  bar.setAttribute("aria-label", "移动端快捷导航");
  const routes = [
    ["首页", "index.html#home", "home"],
    ["活动", "activities.html", "calendar"],
    ["练习", "index.html#exercise", "code"],
    ["作品", "index.html#home-projects", "chip"],
    ["我的", "member.html", "user"],
  ];
  const links = routes.map(menuLink);
  bar.append(...links);
  document.body.append(bar);

  function markLocation() {
    const samePage = links.filter(link => link.pathname === location.pathname);
    const current = samePage.find(link => link.hash === location.hash) || samePage[0];
    for (const link of links) {
      if (link === current) link.setAttribute("aria-current", link.hash ? "location" : "page");
      else link.removeAttribute("aria-current");
    }
  }
  markLocation();
  window.addEventListener("hashchange", markLocation);
}

function setupSiteNavigation() {
  const nav = document.querySelector(".site-nav");
  if (!nav) return;
  const header = nav.closest("header");
  const actions = header.querySelector(".header-actions");
  let active;
  let leaveTimer;

  function closeMenu() {
    clearTimeout(leaveTimer);
    if (!active) return;
    active.button.setAttribute("aria-expanded", "false");
    active.panel.hidden = true;
    active = null;
  }

  function openMenu(menu, pinned = false) {
    clearTimeout(leaveTimer);
    if (menu !== active) {
      closeMenu();
      active = menu;
      menu.panel.hidden = false;
      menu.button.setAttribute("aria-expanded", "true");
      if (narrowNavigation.matches) menu.panel.scrollIntoView({ block: "nearest" });
    }
    menu.pinned = pinned;
  }

  for (const [id, href, links] of navigationMenus) {
    const community = id === "community";
    const root = community ? actions : nav;
    const link = root.querySelector(`:scope > a[href="${href}"]`);
    if (!link) continue;
    const group = document.createElement("div");
    group.className = "site-nav-dropdown";
    link.before(group);
    const button = document.createElement("button");
    button.type = "button";
    if (community) {
      button.className = link.className + " community-toggle";
      button.textContent = link.textContent;
      link.remove();
    } else {
      group.append(link);
      button.className = "site-nav-toggle";
      button.setAttribute("aria-label", link.textContent + "子菜单");
    }
    const panel = document.createElement("div");
    panel.id = id + "-submenu";
    panel.className = "site-nav-submenu";
    panel.hidden = true;
    button.setAttribute("aria-expanded", "false");
    button.setAttribute("aria-controls", panel.id);
    const surface = document.createElement("div");
    surface.className = "site-nav-submenu-surface";
    surface.append(...links.map(menuLink));
    if (community && nav.dataset.adminUrl) {
      surface.append(menuLink(["管理端", nav.dataset.adminUrl, "admin"]));
    }
    panel.append(surface);
    group.append(button, panel);
    const menu = { group, button, panel, pinned: false };

    group.addEventListener("pointerenter", (event) => {
      if (event.pointerType !== "mouse" || narrowNavigation.matches) return;
      if (active === menu) clearTimeout(leaveTimer);
      else if (!active?.panel.contains(document.activeElement)) openMenu(menu);
    });
    group.addEventListener("pointerleave", (event) => {
      if (event.pointerType !== "mouse" || active !== menu || menu.pinned || narrowNavigation.matches) return;
      leaveTimer = setTimeout(() => {
        if (!panel.contains(document.activeElement)) closeMenu();
      }, 170);
    });
    button.addEventListener("click", () => {
      if (active === menu && menu.pinned) closeMenu();
      else openMenu(menu, true);
    });
    button.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
      event.preventDefault();
      openMenu(menu, true);
      const target = event.key === "ArrowDown" ? surface.firstElementChild : surface.lastElementChild;
      target.focus();
    });
    panel.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
      event.preventDefault();
      const row = event.target.closest("a");
      const target = event.key === "ArrowDown"
        ? row.nextElementSibling || surface.firstElementChild
        : row.previousElementSibling || surface.lastElementChild;
      target.focus();
    });
  }

  function markCurrent() {
    const current = location.pathname.split("/").pop() + location.hash;
    const links = [...nav.querySelectorAll(":scope > a, .site-nav-dropdown > a")];
    const selected = links.find((link) => link.getAttribute("href") === current)
      || links.find((link) => link.pathname === location.pathname && !link.hash);
    for (const link of links) {
      if (link === selected) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    for (const link of header.querySelectorAll(".site-nav-submenu a")) {
      if (link.getAttribute("href") === current) link.setAttribute("aria-current", link.hash ? "location" : "page");
      else link.removeAttribute("aria-current");
    }
  }
  markCurrent();
  window.addEventListener("hashchange", markCurrent);
  header.addEventListener("click", (event) => {
    if (event.target.closest("a")) closeMenu();
  });
  // On small screens a submenu is in the document flow. Collapsing it during
  // pointerdown would move the next link out from under the user's finger.
  document.addEventListener("pointerdown", (event) => {
    if (!header.contains(event.target)) closeMenu();
  });
  document.addEventListener("focusin", (event) => {
    if (!active || active.group.contains(event.target)) return;
    if (!narrowNavigation.matches || !header.contains(event.target) || event.target.matches(":focus-visible")) {
      closeMenu();
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !active) return;
    event.preventDefault();
    if (active.panel.contains(document.activeElement)) active.button.focus({ preventScroll: true });
    closeMenu();
  });
  setupCompactMenu(header, nav, closeMenu);
}

function followLegacySection() {
  if (location.hash === "#members" || location.hash === "#member-roster") {
    const roster = document.getElementById("member-roster");
    if (roster) roster.open = true;
  }
  if (document.body.dataset.page === "home" && location.hash === "#projects") {
    location.replace("about.html#projects");
    return;
  }
  const link = fragmentDestination();
  if (link?.matches("[data-archive-destinations] a[href]")) location.replace(link.href);
}

function setupSiteReveals() {
  if (!("IntersectionObserver" in window)) return;
  const items = document.querySelectorAll("[data-reveal]");
  if (!items.length) return;
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const entranceObserver = new IntersectionObserver((entries) => {
    for (const { target, isIntersecting } of entries) {
      if (!isIntersecting) continue;
      entranceObserver.unobserve(target);
      const containsDestination = destinationSurface && target.contains(destinationSurface);
      if (!containsDestination && !reducedMotion.matches && !target.contains(document.activeElement)) {
        target.classList.add("is-revealing");
      }
    }
  }, { rootMargin: "-104px 0px -32px" });

  function clearReveal(event) {
    if (event.animationName === "site-entrance") event.target.classList.remove("is-revealing");
  }

  document.body.addEventListener("animationend", clearReveal);
  document.body.addEventListener("animationcancel", clearReveal);
  // Re-arm photo sections once they leave the viewport completely, outside the entrance offset.
  const exitObserver = new IntersectionObserver((entries) => {
    for (const { target, isIntersecting } of entries) {
      if (isIntersecting) continue;
      target.classList.remove("is-revealing");
      entranceObserver.observe(target);
    }
  });
  items.forEach((item) => {
    if (item.querySelector("img")) exitObserver.observe(item);
    entranceObserver.observe(item);
  });
}

// Reuse only images that are still published, including after an album is edited.
function setupHonorDisplay() {
  const stage = document.querySelector(".award-stage");
  if (!stage) return;

  const cover = id => document.querySelector("#" + id + " .archive-cover img");
  function findPhoto(id, filename) {
    const photos = document.querySelectorAll("#" + id + " .archive-media img");
    return [...photos].find(image => new URL(image.src).pathname.endsWith("/" + filename + ".webp"));
  }

  const frames = [
    cover("honor-awards-2026"),
    cover("honor-may-fourth"),
    findPhoto("honor-may-fourth", "society-003") || cover("honor-wall")
  ].filter(Boolean);
  if (frames.length) {
    for (const source of frames) {
      const frame = document.createElement("span");
      frame.className = "award-frame";
      const image = source.cloneNode();
      image.loading = "eager";
      image.alt = "";
      frame.append(image);
      stage.append(frame);
    }
    stage.parentElement.classList.add("has-awards");
  }

  // Use landscape covers on the shelves without changing any gallery links or order.
  for (const [id, filename] of [["honor-awards-2026", "awards-2026-003"], ["honor-awards-history", "awards-history-009"]]) {
    const photo = findPhoto(id, filename);
    if (photo && cover(id)) cover(id).src = photo.src;
  }

  for (const album of document.querySelectorAll(".archive-groups > div")) {
    album.setAttribute("data-reveal", "");
    const details = album.querySelector("details");
    album.querySelector(".archive-count").prepend(siteIcon("stack"));
    const intro = album.querySelector(".archive-intro");
    if (intro) {
      if (album.id === "research-detail") {
        const description = document.createElement("span");
        description.className = "archive-intro";
        description.textContent = [...intro.children].map(p => p.textContent).join("\n");
        album.querySelector(".archive-group-title").append(description);
        intro.remove();
      } else {
        details.querySelector("summary").after(intro);
      }
    }
    // Opening a card moves its gallery onto a full row. Keep its control in view.
    details.addEventListener("toggle", () => {
      if (album.closest("[hidden]")) return;
      const box = details.querySelector("summary").getBoundingClientRect();
      if (box.top < 84 || box.bottom > window.innerHeight - 64) {
        album.scrollIntoView({ block: "start", behavior: navigationMotion.matches ? "smooth" : "instant" });
      }
    });
  }
}

function setupResultCounters() {
  const row = document.querySelector(".home-results, .honor-totals");
  if (!row || !navigationMotion.matches || !("IntersectionObserver" in window)) return;
  const observer = new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting) return;
    observer.disconnect();
    const counters = [...row.querySelectorAll("strong, dd")].map(item => {
      const node = item.firstChild;
      const label = node?.data || "";
      return { node, label, value: parseInt(label.match(/\d+/)?.[0], 10) };
    }).filter(counter => Number.isFinite(counter.value));
    const start = performance.now();
    function draw(now) {
      const elapsed = navigationMotion.matches && !document.hidden ? now - start : 2000;
      counters.forEach(({ node, label, value }, index) => {
        const progress = Math.min(1, Math.max(0, (elapsed - index * 100) / 1400));
        const current = Math.round(value * (1 - (1 - progress) ** 4));
        node.data = label.replace(/\d+/, String(current));
      });
      if (elapsed < 1400 + counters.length * 100) requestAnimationFrame(draw);
    }
    requestAnimationFrame(draw);
  }, { threshold: .25 });
  observer.observe(row);
}

// A single, viewport-bound canvas for the two covers. No frames below the fold.
function setupCoverLight() {
  const canvas = document.querySelector(".cover-light");
  const ctx = canvas?.getContext("2d");
  if (!ctx) return;
  const gold = document.body.classList.contains("honors-page");
  const tint = gold ? "#ffcf76" : "#89eaff";
  const points = Array.from({ length: gold ? 150 : 90 }, () => ({
    x: Math.random(), y: .15 + Math.random() * .73,
    radius: .45 + Math.random() * 1.35, phase: Math.random() * Math.PI * 2
  }));
  let width, height, colors, frame = 0, last = 0, visible = true;

  function paint(time) {
    ctx.clearRect(0, 0, width, height);
    const shift = Math.sin(time * .72) * height * .02;
    if (gold) {
      ctx.strokeStyle = colors;
      ctx.lineWidth = .8;
      for (let i = 0; i < 17; i++) {
        ctx.beginPath();
        ctx.globalAlpha = .14 + i * .017;
        ctx.moveTo(0, height * .65 + i * 4);
        ctx.bezierCurveTo(width * .24, height * 1.23 - i * 7, width * .46, height * .77 - i * 3, width * .68, height * .74 + shift + i * 3);
        ctx.quadraticCurveTo(width * .88, height * .82, width, height * .59 + shift - i * 6);
        ctx.stroke();
      }
    } else {
      ctx.save();
      ctx.globalAlpha = .24 + .06 * Math.sin(time);
      ctx.translate(width * (.62 + .14 * Math.cos(time * .45)), height * .91 + shift);
      ctx.scale(width * .42, height * .19);
      ctx.fillStyle = colors;
      ctx.fillRect(-1, -1, 2, 2);
      ctx.restore();
    }
    points.forEach(({ x, y, phase, radius }, i) => {
      if (width < 700 && (i % 2 || y < .55)) return;
      if (x < .5 && y < .75 || gold && x > .53 && x < .84 && y > .27 && y < .8) return;
      const px = x * width + Math.cos(time * .6 + phase) * 9;
      const py = y * height + Math.sin(time * .7 + phase) * 10;
      ctx.globalAlpha = .48 + .43 * Math.cos(time * 1.6 + phase);
      ctx.fillStyle = i % 3 ? tint : "#fff";
      ctx.beginPath();
      ctx.arc(px, py, radius, 0, 2 * Math.PI);
      ctx.fill();
      if (i % 9 === 0) {
        ctx.fillRect(px - 4, py - .5, 8, 1);
        ctx.fillRect(px - .5, py - 4, 1, 8);
      }
    });
  }

  function tick(now) {
    if (now - last >= 40) {
      paint(now / 1000);
      last = now;
    }
    frame = requestAnimationFrame(tick);
  }
  function sync() {
    cancelAnimationFrame(frame);
    if (!document.hidden && visible && navigationMotion.matches) frame = requestAnimationFrame(tick);
    canvas.closest(".hero").classList.toggle("cover-idle", !visible || document.hidden);
  }
  function resize() {
    width = canvas.clientWidth;
    height = canvas.clientHeight;
    const scale = Math.min(1.5, window.devicePixelRatio || 1);
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    if (gold) {
      colors = ctx.createLinearGradient(0, 0, width, 0);
      colors.addColorStop(0, tint);
      colors.addColorStop(.3, "#7cb0df");
      colors.addColorStop(.76, "#3867ba");
      colors.addColorStop(1, "#ffdf8d");
    } else {
      colors = ctx.createRadialGradient(0, 0, 0, 0, 0, 1);
      colors.addColorStop(0, tint);
      colors.addColorStop(1, "#89eaff00");
    }
    paint(0);
  }

  resize();
  if ("ResizeObserver" in window) new ResizeObserver(resize).observe(canvas);
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      sync();
    }).observe(canvas);
  }
  document.addEventListener("visibilitychange", sync);
  navigationMotion.addEventListener("change", sync);
  sync();
}

function setupArchiveFilters() {
  const filters = document.querySelector(".archive-filters");
  if (!filters) return;
  const section = filters.parentElement;
  const cards = section.querySelector(".archive-records");
  const albums = section.querySelector(".archive-groups");
  const groups = [...(albums?.children || [])];
  const labels = {
    "honor-may-fourth": "社团荣誉", "honor-wall": "社团荣誉",
    "honor-awards-2026": "2026 获奖", "honor-awards-history": "历年竞赛",
    "research-detail": "科研成果"
  };
  const rows = [];
  if (cards) rows.push([cards, document.body.classList.contains("activities-page") ? "活动记录" : "荣誉动态"]);
  for (const group of groups) rows.push([group, labels[group.id] || "现场图集"]);
  const choices = [...new Set(rows.map(([, category]) => category))];
  if (choices.length < 2) return;
  function select(label) {
    for (const [node, category] of rows) node.hidden = label !== "全部" && category !== label;
    if (albums) albums.hidden = groups.every((group) => group.hidden);
    for (const button of filters.children) button.setAttribute("aria-pressed", String(button.textContent === label));
  }
  for (const label of ["全部", ...choices]) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.addEventListener("click", () => select(label));
    filters.append(button);
  }
  filters.hidden = false;
  select("全部");
  window.addEventListener("hashchange", () => {
    const target = fragmentDestination();
    if (target && section.contains(target) && target.closest("[hidden]")) {
      select("全部");
      target.scrollIntoView();
    }
  });
}

function setupArchiveGroups() {
  const pageSize = 12;
  document.querySelectorAll(".archive-group").forEach((group, index) => {
    const media = group.querySelector(".archive-media");
    if (!media) return; // Empty galleries contain a message instead of a grid.
    const photos = [...media.querySelectorAll("figure")];
    group.addEventListener("toggle", () => {
      if (group.open) animateNavigation(photos[0], "feedback");
    });
    if (photos.length <= pageSize) return;
    photos.slice(pageSize).forEach((photo) => { photo.hidden = true; });

    const pagination = document.createElement("div");
    const progress = document.createElement("span");
    const button = document.createElement("button");
    pagination.className = "archive-pagination";
    progress.setAttribute("aria-live", "polite");
    button.className = "button button-outline";
    button.type = "button";
    media.id = "archive-photos-" + (index + 1);
    button.setAttribute("aria-controls", media.id);
    pagination.append(progress, button);
    media.after(pagination);

    let visible = pageSize;
    function updateProgress() {
      const remaining = photos.length - visible;
      progress.textContent = "已显示 " + visible + " / " + photos.length + " 张";
      button.textContent = "再看 " + Math.min(pageSize, remaining) + " 张";
      button.hidden = remaining === 0;
    }

    button.addEventListener("click", () => {
      const next = photos.slice(visible, visible + pageSize);
      next.forEach((photo) => { photo.hidden = false; });
      visible += next.length;
      next[0].querySelector("a").focus();
      animateNavigation(next[0], "feedback");
      updateProgress();
    });
    updateProgress();
  });
}

function displayOccasion() {
  const banner = document.querySelector("[data-occasion]");
  if (!banner) return;
  const date = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai", year: "numeric", month: "numeric", day: "numeric",
  }).formatToParts();
  const parts = Object.fromEntries(date.map(({ type, value }) => [type, Number(value)]));
  let message = "";
  if (parts.month === 4 && parts.day === 1 && parts.year > 2019) {
    message = `自由编程协会成立 ${parts.year - 2019} 周年。祝每一位成员在探索中找到热爱！`;
  } else if (parts.month === 5 && parts.day === 4) {
    message = "五四青年节快乐！愿大家继续用代码探索、分享和创造。";
  }
  if (message) {
    banner.textContent = message;
    banner.hidden = false;
  }
}

function showTrainingAwards() {
  import("./achievements.js").then(module => module.checkAwards()).catch(() => {
    // If loading failed, the next heartbeat can try again.
  });
}

// One visible tab is sufficient to keep its browser session online. Heartbeats
// never extend the cookie lifetime or report activity from a hidden page.
function watchSessionActivity(report, currentAdminOnly) {
  if (!document.body.hasAttribute("data-session-watch")) return;
  const monitor = typeof report === "function";
  let timer;
  let flight;
  function stop() {
    clearTimeout(timer);
    flight?.abort();
    flight = null;
  }
  async function beat() {
    if (document.hidden || flight) return;
    const currentOnly = currentAdminOnly?.();
    const controller = new AbortController();
    flight = controller;
    const timeout = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch("/api/session/heartbeat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ monitor, currentOnly }),
        signal: controller.signal,
      });
      if (controller !== flight) return;
      if (response.status === 401) {
        stop();
        const next = location.pathname.slice(1) || "index.html";
        location.replace("/login.html?expired=1&next=" + encodeURIComponent(next) + location.hash);
        return;
      }
      if (response.status === 403) {
        stop();
        if (monitor) location.replace("/member.html");
        return;
      }
      if (!response.ok) throw new Error();
      const result = await response.json();
      if (controller === flight) {
        report?.(result, currentOnly);
        if (result.achievementPending) showTrainingAwards();
      }
    } catch {
      if (controller === flight) report?.(null, currentOnly);
    } finally {
      clearTimeout(timeout);
      if (controller === flight) {
        flight = null;
        timer = setTimeout(beat, 5000);
      }
    }
  }
  function sync() {
    stop();
    if (!document.hidden) beat();
  }
  document.addEventListener("visibilitychange", sync);
  window.addEventListener("pagehide", stop);
  window.addEventListener("pageshow", event => { if (event.persisted) sync(); });
  beat();
}

if (document.body.dataset.page !== "admin") watchSessionActivity();
displayOccasion();
const photoHeader = document.querySelector(":is(.home-page, .archive-page) .site-header");
if (photoHeader) setupSiteHeader(photoHeader);
setupSiteNavigation();
setupMobileNavigation();
for (const node of document.querySelectorAll("[data-icon]")) node.append(siteIcon(node.dataset.icon));
if (["home", "archive-legacy"].includes(document.body.dataset.page)) {
  followLegacySection();
  window.addEventListener("hashchange", followLegacySection);
}
if (document.querySelector(".cover-light")) {
  setupHonorDisplay();
  setupResultCounters();
  setupCoverLight();
}
setupArchiveFilters();
setupSiteReveals();
setupArchiveGroups();
if (document.querySelector(".photo-dialog") && !document.querySelector("[data-gallery]")) {
  // Older preview servers can serve only the original asset names.
  const album = document.body.hasAttribute("data-album-module") ? import("./photo-dialog.js") : import("./home.js");
  album.catch(() => { /* Photo links still open the original images. */ });
}
setupNavigationMotion();

if (document.body.matches(".home-page, .about-page, .honors-page, .login-page") || document.querySelector("[data-robot-demo], [data-corner]")) {
  import("./discover.js").catch(() => { /* Optional effects must never block navigation. */ });
}
