import { loginCircle, loginEase, loginMix, loginUnit } from "./login-geometry.js";

export const loginBurstCount = 4;
const loginBurstRise = .18;
const loginBurstReturn = .8;
export const loginVoidDelay = .4;
const loginVoidLaunch = .22;
const loginVoidPullDuration = .56;
const loginVoidPullDistanceDelay = .39;
const loginVoidPullDistanceDuration = .46;
const loginVoidFlightSpeed = .5;
const loginVoidFlightDuration = 1.24;
const loginVoidRebuildAt = loginVoidFlightDuration / loginVoidFlightSpeed;
const loginVoidRebuild = 1.6;
export const loginVoidRelease = loginVoidRebuildAt + loginVoidRebuild;

export function paintLoginGlow(context, image, x, y, radiusX, radiusY, alpha) {
  context.globalAlpha = alpha;
  context.drawImage(image, x - radiusX, y - radiusY, radiusX * 2, radiusY * 2);
}

export function updateLoginBursts(bursts, time) {
  for (let index = bursts.length - 1; index >= 0; index -= 1) {
    const burst = bursts[index];
    const age = Math.max(0, time - burst.start);
    if (age >= loginBurstRise + loginBurstReturn) {
      bursts.splice(index, 1);
      continue;
    }
    burst.power = age < loginBurstRise ? 1 - (1 - age / loginBurstRise) ** 2.4
      : 1 - loginEase((age - loginBurstRise) / loginBurstReturn);
  }
}

export function scatterLoginPoint(x, y, { bursts, position }, weight = 1) {
  let shiftX = 0;
  let shiftY = 0;
  for (const burst of bursts) {
    const dx = x - burst.x;
    const dy = y - burst.y;
    const distanceSquared = dx * dx + dy * dy;
    const radiusSquared = 151 ** 2;
    if (distanceSquared >= radiusSquared) continue;
    const falloff = 1 - distanceSquared / radiusSquared;
    const strength = 73 * burst.power * falloff * falloff / Math.sqrt(distanceSquared + 15 ** 2);
    shiftX += (dx - dy * burst.spin) * strength;
    shiftY += (dy + dx * burst.spin) * strength;
  }
  const cap = 94;
  const distanceSquared = shiftX * shiftX + shiftY * shiftY;
  const scale = distanceSquared > cap * cap ? cap / Math.sqrt(distanceSquared) : 1;
  position[0] = x + shiftX * scale * weight;
  position[1] = y + shiftY * scale * weight;
  return position;
}

export function scatterLoginStar(x, y, box, interaction, depth) {
  const { left, top, scale } = box;
  const position = scatterLoginPoint((x - left) / scale, (y - top) / scale, interaction, .43 + depth * 5);
  position[0] = left + position[0] * scale;
  position[1] = top + position[1] * scale;
  return position;
}

export function advanceLoginVoid(hole, box, now) {
  const age = hole.releasedAt === null ? 0 : Math.max(0, now - hole.releasedAt);
  const flightAge = age * loginVoidFlightSpeed;
  const launch = loginUnit(flightAge / loginVoidLaunch);
  hole.flight = Math.min(flightAge, loginVoidFlightDuration);
  hole.home = loginEase(loginUnit((age - loginVoidRebuildAt) / loginVoidRebuild));
  hole.fragments = (1 - (1 - launch) ** 4) * (1 - hole.home);
  if (hole.releasedAt === null) {
    hole.age = Math.max(0, now - hole.startedAt);
    hole.x = hole.targetX;
    hole.y = hole.targetY;
    hole.opacity = loginEase(loginUnit(hole.age / .23));
  } else {
    hole.opacity = hole.releaseOpacity * (1 - loginUnit(flightAge / .27)) ** 2;
  }
  hole.sceneX = (hole.x - box.left) / box.scale;
  hole.sceneY = (hole.y - box.top) / box.scale;
  hole.unlit = Math.max(hole.fragments, loginEase(loginUnit(hole.age / loginVoidPullDuration)) * (1 - hole.home));
  hole.maxSegmentSquared = (62 / box.scale) ** 2;
  hole.trailCount = 0;
}

function loginVoidTwist(radiusRatio) {
  return 3.05 * loginEase(loginUnit((2.85 - radiusRatio) / 1.91));
}

function pullLoginPoint(x, y, centerX, centerY, scale, hole) {
  const dx = x - centerX;
  const dy = y - centerY;
  const distance = Math.sqrt(dx * dx + dy * dy);
  const depth = Math.min(1, distance * scale * hole.inverseReach);
  const fall = loginUnit((hole.age - depth * loginVoidPullDistanceDelay)
    / (loginVoidPullDuration + depth * loginVoidPullDistanceDuration));
  const point = hole.point;
  if (fall === 0 || fall === 1) {
    point[0] = x;
    point[1] = y;
    point[2] = 1 - fall;
    return;
  }
  const radius = hole.radius / scale;
  const inner = Math.min(distance, radius * .47);
  const pulled = loginMix(inner, distance, (1 - fall) ** 3);
  const radiusRatio = pulled / radius;
  const cross = loginEase(loginUnit((.99 - radiusRatio) / .52));
  const angle = fall * .88 + loginVoidTwist(radiusRatio) - loginVoidTwist(distance / radius);
  const cos = Math.cos(angle);
  const sin = Math.sin(angle);
  const radialX = distance > .001 ? dx / distance : 1;
  const radialY = distance > .001 ? dy / distance : 0;
  const turnX = radialX * cos - radialY * sin;
  const turnY = radialX * sin + radialY * cos;
  point[0] = centerX + turnX * pulled;
  point[1] = centerY + turnY * pulled;
  point[2] = 1 - cross;
}

function releaseLoginPoint(x, y, centerX, centerY, scale, hole, seed) {
  // Mix the stable seed before splitting it into independent viewport coordinates.
  let destination = Math.floor(seed * 0x100000000);
  destination = Math.imul(destination ^ (destination >>> 16), 0x85ebca6b);
  destination = Math.imul(destination ^ (destination >>> 13), 0xc2b2ae35);
  destination ^= destination >>> 16;
  const { left, right, top, bottom } = hole.bounds;
  const { flight, home, point, gravity, bedScale } = hole;
  const lateral = ((destination & 0xffff) + .5) / 0x10000;
  const loft = ((destination >>> 16) + .5) / 0x10000;
  const variation = destination ^ (destination >>> 11);
  const layer = (variation & 0xff) / 0xff;
  const range = ((variation >>> 8) & 0xff) / 0xff;
  const reach = Math.min(1, .34 + 2.7 * range);
  const coastAt = loginMix(.155, .247, ((variation >>> 16) & 0xff) / 0xff);

  let startX = hole.x + (loft - .5) * hole.radius * .72;
  let startY = hole.y + (lateral - .5) * hole.radius * .72;
  let startSize = 0;
  // Points that are still visible leave from their current position in the inward spiral.
  if (hole.age < loginVoidPullDuration + loginVoidPullDistanceDelay + loginVoidPullDistanceDuration) {
    pullLoginPoint(x, y, centerX, centerY, scale, hole);
    const pulledX = hole.x + (point[0] - centerX) * scale;
    const pulledY = hole.y + (point[1] - centerY) * scale;
    const outside = Math.max(left - pulledX, pulledX - right, top - pulledY, pulledY - bottom);
    startSize = point[2] * (1 - loginUnit((outside - 5) / 20));
    const visible = loginUnit(startSize / .035);
    startX = loginMix(startX, pulledX, visible);
    startY = loginMix(startY, pulledY, visible);
  }

  const floor = bottom - (6 + 39 * layer) * bedScale;
  const reachX = loginMix(hole.x, loginMix(left, right, lateral), reach);
  const reachY = loginMix(Math.min(hole.y, floor), loginMix(top, floor, loft), reach);
  const climb = loginUnit((startY - reachY) / (bottom - top));
  const drag = loginMix(7.6, 13.8, seed) + 7.5 * climb;
  const coastDrag = Math.exp(-drag * coastAt);
  // Gravity acts during the push. The falling arc inherits the velocity at the handoff.
  const lift = (reachY - startY - .5 * gravity * coastAt ** 2) / (1 - coastDrag);
  let spread;
  let screenY;
  if (flight <= coastAt) {
    spread = 1 - Math.exp(-drag * flight);
    screenY = startY + lift * spread + .5 * gravity * flight ** 2;
  } else {
    const coast = flight - coastAt;
    const velocity = lift * drag * coastDrag + gravity * coastAt;
    const impactSpeed = Math.sqrt(velocity ** 2 + 2 * gravity * (floor - reachY));
    const impactAt = (impactSpeed - velocity) / gravity;
    let driftTime = flight;
    if (coast <= impactAt) {
      screenY = reachY + (velocity + .5 * gravity * coast) * coast;
    } else {
      const contact = coast - impactAt;
      const slideTime = .14;
      const slide = Math.min(contact, slideTime);
      driftTime = coastAt + impactAt + .28 * slide * (1 - slide / (2 * slideTime));
      const rebound = Math.min(impactSpeed * (.10 + .11 * seed), gravity * .061);
      const hop = Math.min(contact, 2 * rebound / gravity);
      screenY = floor - hop * (rebound - .5 * gravity * hop);
    }
    spread = 1 - Math.exp(-drag * driftTime);
  }

  const screenX = loginMix(startX, reachX, spread);
  const targetX = centerX + (screenX - hole.x) / scale;
  const targetY = centerY + (screenY - hole.y) / scale;
  const rebuild = home + (seed - .5) * home * (1 - home) * .35;
  point[0] = loginMix(targetX, x, rebuild);
  point[1] = loginMix(targetY, y, rebuild);
  point[2] = Math.max(startSize, loginUnit(flight * (10 + 7 * seed)));
  return point;
}

export function bendLoginPoint(x, y, centerX, centerY, scale, hole, seed) {
  const { flight, home, point } = hole;
  if (flight === 0) {
    pullLoginPoint(x, y, centerX, centerY, scale, hole);
    return point;
  }
  if (home < 1) return releaseLoginPoint(x, y, centerX, centerY, scale, hole, seed);
  point[0] = x;
  point[1] = y;
  point[2] = 1;
  return point;
}

export function bendLoginScenePoint(x, y, box, hole, seed) {
  return bendLoginPoint(x, y, hole.sceneX, hole.sceneY, box.scale, hole, seed);
}

export function trailLoginPoint(hole, x, y, scale, width) {
  if (hole.trailCount >= hole.trails.length || hole.opacity < .03 || hole.releasedAt !== null) return;
  const dx = x - hole.x;
  const dy = y - hole.y;
  const squared = dx * dx + dy * dy;
  if (squared < hole.radius ** 2 || squared > hole.trailReachSquared) return;
  const distance = Math.sqrt(squared);
  const length = Math.min(hole.radius * .25, width * scale * 1.6);
  const twist = loginVoidTwist(distance / hole.radius);
  const tail = hole.trailCount;
  hole.trails[tail] = x;
  hole.trails[tail + 1] = y;
  for (let step = 1; step <= 2; step += 1) {
    const outer = distance + length * step / 2;
    const angle = loginVoidTwist(outer / hole.radius) - twist;
    const cos = Math.cos(angle);
    const sin = Math.sin(angle);
    const stretch = outer / distance;
    hole.trails[tail + step * 2] = hole.x + (dx * cos - dy * sin) * stretch;
    hole.trails[tail + step * 2 + 1] = hole.y + (dx * sin + dy * cos) * stretch;
  }
  hole.trailCount += 6;
}

export function paintLoginRipples(context, bursts, box, now) {
  if (!bursts.length) return;
  context.save();
  context.globalCompositeOperation = "lighter";
  context.lineJoin = "round";
  for (const burst of bursts) {
    const x = box.left + burst.x * box.scale;
    const y = box.top + burst.y * box.scale;
    for (let ring = 0; ring < 3; ring += 1) {
      const age = (now - burst.start - ring * .10) / (.71 - ring * .045);
      if (age <= 0 || age >= 1) continue;
      const radius = 7 + (1 - (1 - age) ** 1.45) * (102 - ring * 11);
      const opacity = loginUnit(age * 19) * (1 - age) ** 1.9;
      context.beginPath();
      for (let step = 0; step < 48; step += 1) {
        const angle = step * loginCircle / 48;
        const wave = radius * (1 + .032 * Math.sin(angle * 5 + age * 4 + ring)
          + .016 * Math.cos(angle * 3 - age * 3 + burst.spin));
        const px = x + Math.cos(angle) * wave;
        const py = y + Math.sin(angle) * wave * .78;
        if (step === 0) context.moveTo(px, py);
        else context.lineTo(px, py);
      }
      context.closePath();
      context.strokeStyle = "#478fff";
      context.globalAlpha = opacity * .19;
      context.lineWidth = 4.8 + age * 2.5;
      context.stroke();
      context.strokeStyle = ring === 0 ? "#bbebff" : "#78bbfe";
      context.globalAlpha = opacity * (.65 - ring * .10);
      context.lineWidth = 1.16;
      context.stroke();
    }
  }
  context.restore();
}

export function paintLoginVoid(context, hole, corona) {
  const { x, y, opacity, trails, trailCount } = hole;
  if (opacity <= 0) return;
  const radius = hole.radius * (.76 + .24 * opacity);
  context.save();
  context.lineCap = "round";
  context.globalCompositeOperation = "lighter";
  paintLoginGlow(context, corona, x, y, radius * 3.25, radius * 3.25, opacity * .22);
  context.beginPath();
  for (let index = 0; index < trailCount; index += 6) {
    context.moveTo(trails[index], trails[index + 1]);
    context.lineTo(trails[index + 2], trails[index + 3]);
    context.lineTo(trails[index + 4], trails[index + 5]);
  }
  context.strokeStyle = "#6fbaff";
  context.lineWidth = 1.05;
  context.globalAlpha = opacity * .58;
  context.stroke();

  context.globalCompositeOperation = "source-over";
  context.fillStyle = "#02030a";
  context.globalAlpha = opacity;
  context.beginPath();
  context.arc(x, y, radius, 0, loginCircle);
  context.fill();
  context.restore();
}
