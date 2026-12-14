const loginSceneWidth = 680;
const loginSceneHeight = 544;
const loginRootX = 340;
const loginRootY = 441;
const loginCubeY = 221;
const loginCubeSide = 123;
const loginWaterEye = 119;
const loginLens = 710;
const loginOpeningDuration = 1.65;
const loginScatterDuration = .84;
const loginMorphDuration = 3.15;
const loginDensity = 1.5;
const loginBurstCount = 4;
const loginBurstRise = .18;
const loginBurstReturn = .8;
const loginCodeHoverDuration = .2;
const loginTapSlopSquared = 8 ** 2;
const loginVoidDelay = .4;
const loginVoidLaunch = .22;
const loginVoidPullDuration = .56;
const loginVoidPullDistanceDelay = .39;
const loginVoidPullDistanceDuration = .46;
const loginVoidFlightSpeed = .5;
const loginVoidFlightDuration = 1.24;
const loginVoidRebuildAt = loginVoidFlightDuration / loginVoidFlightSpeed;
const loginVoidRebuild = 1.6;
const loginVoidRelease = loginVoidRebuildAt + loginVoidRebuild;
const loginCircle = 2 * Math.PI;
const loginCodeMarks = [
  ["{}", 606, 63, 28, .70, true],
  ["while()", 82, 92, 15, .53, true],
  ["for", 626, 237, 15, .47, true],
  ["</>", 37, 253, 17, .35, false],
  ["#include", 105, 380, 13, .28, false],
  ["0x01", 617, 369, 14, .32, false],
  ["[]", 272, 31, 14, .27, false],
];

function loginUnit(value) {
  return Math.min(1, Math.max(0, value));
}

function loginMix(start, end, fraction) {
  return start + (end - start) * fraction;
}

function loginEase(fraction) {
  return fraction * fraction * (3 - 2 * fraction);
}

function loginBezier(curve, fraction) {
  const rest = 1 - fraction;
  const a = rest ** 3;
  const b = 3 * rest ** 2 * fraction;
  const c = 3 * rest * fraction ** 2;
  const d = fraction ** 3;
  return curve[0].map((coordinate, axis) => a * coordinate + b * curve[1][axis]
    + c * curve[2][axis] + d * curve[3][axis]);
}

function createLoginGeometry() {
  let seed = 619823;
  function random() {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  }

  const vertices = Array.from({ length: 8 }, (_, index) => [
    index & 1 ? loginCubeSide : -loginCubeSide,
    index & 2 ? loginCubeSide : -loginCubeSide,
    index & 4 ? loginCubeSide : -loginCubeSide,
  ]);
  const edges = vertices.flatMap((_, start) => [1, 2, 4]
    .filter((axis) => !(start & axis))
    .map((axis) => [start, start | axis]));
  const faces = [
    [0, 2, 6, 4], [1, 5, 7, 3], [0, 4, 5, 1],
    [2, 3, 7, 6], [0, 1, 3, 2], [4, 6, 7, 5],
  ];
  const colors = [
    ["#2e3eaa", .48], ["#374fd4", .63], ["#875cfc", .59], ["#427eff", .82],
    ["#4bc4ff", .83], ["#a6e9ff", .93], ["#e0fdff", 1],
  ];
  const groups = colors.flatMap(([color, opacity], hue) => [.76, 1.26, 2.02].map((size) => ({
    color, opacity, size, hue, points: [],
  })));

  function addParticle([x, y, z], spread, core = false) {
    const angle = random() * loginCircle;
    const radius = spread * Math.sqrt(random());
    const treeX = x + Math.cos(angle) * radius;
    const treeY = y + Math.sin(angle) * radius;
    const treeZ = z + (random() - .5) * spread * 1.85;
    const tint = random();
    const hue = core && tint > .66 ? (tint > .95 ? 6 : 5)
      : tint > .81 ? 4
      : tint > .46 ? 3
      : treeZ < -50 || (treeX > 60 && tint < .23) ? 2
      : tint > .18 ? 1 : 0;
    const brightness = random();
    const size = brightness > .93 ? 2 : Number(brightness > .59);
    const scatterAngle = random() * loginCircle;
    const scatterRadius = 85 + 310 * Math.sqrt(random());
    const scatterX = Math.cos(scatterAngle) * scatterRadius;
    const scatterY = loginCubeY + Math.sin(scatterAngle) * scatterRadius * .63;
    const scatterZ = (random() - .5) * 455;
    const pole = random() * 2 - 1;
    const orbRadius = 45 + 19 * Math.cbrt(random());
    const orbRing = Math.sqrt(1 - pole * pole) * orbRadius;
    const orbAngle = random() * loginCircle;

    const cube = Array.from({ length: 3 }, () => (2 * random() - 1) * loginCubeSide);
    const surface = random();
    if (surface < .33) {
      const [start, end] = edges[Math.floor(random() * edges.length)];
      const t = random();
      for (let axis = 0; axis < 3; axis += 1) {
        cube[axis] = loginMix(vertices[start][axis], vertices[end][axis], t) + (random() - .5) * 4;
      }
    } else if (surface < .91) {
      const axis = Math.floor(random() * 3);
      cube[axis] = (random() < .5 ? -1 : 1) * (loginCubeSide + (random() - .5) * 5);
    }

    groups[hue * 3 + size].points.push({
      treeX, treeY, treeZ, cubeX: cube[0], cubeY: cube[1], cubeZ: cube[2],
      scatterX, scatterY, scatterZ,
      originX: Math.sin(orbAngle) * orbRing,
      originY: 133 + pole * orbRadius,
      originZ: Math.cos(orbAngle) * orbRing,
      delay: Math.max(0, treeY / 820 + random() * .22 - .045),
      curl: (random() - .5) * 172,
      sway: random() - .5,
    });
  }

  function addBough(curve, count, spread, core) {
    for (let index = 0; index < count; index += 1) {
      const fraction = (index + random()) / count;
      addParticle(loginBezier(curve, fraction), spread * (1 - .76 * fraction), core && index % 4 !== 0);
    }
  }

  // Limb tips sit in front of and behind the trunk, so the crown changes with the camera.
  const limbs = [
    [[[2, 114, 4], [-38, 173, 38], [-175, 154, 55], [-252, 232, 55]], 143, 16, 6],
    [[[3, 167, 1], [-62, 224, 6], [-164, 193, 6], [-230, 297, 13]], 138, 13, 6],
    [[[4, 208, -4], [-45, 277, -15], [-132, 251, -54], [-176, 350, -66]], 126, 12, 5],
    [[[7, 246, -8], [-20, 309, -26], [-77, 324, -81], [-100, 374, -94]], 92, 11, 4],
    [[[9, 157, 3], [52, 202, 35], [183, 176, 42], [245, 251, 81]], 154, 16, 6],
    [[[8, 212, 0], [77, 263, 33], [142, 230, 69], [211, 328, 89]], 137, 13, 6],
    [[[10, 254, -9], [30, 306, 9], [97, 287, 31], [137, 365, 29]], 104, 11, 4],
    [[[6, 149, -7], [-30, 220, -44], [-92, 170, -118], [-161, 253, -146]], 96, 13, 4],
    [[[4, 177, -9], [45, 209, -55], [149, 195, -98], [203, 274, -141]], 91, 11, 5],
    [[[7, 200, 7], [45, 223, 76], [28, 229, 109], [65, 277, 147]], 105, 10, 4],
    [[[7, 226, 0], [-32, 254, 51], [-57, 241, 100], [-90, 298, 128]], 101, 11, 4],
    [[[7, 266, -9], [8, 306, -8], [13, 342, -24], [39, 400, -35]], 159, 13, 4],
  ];

  addBough([[0, 0, 0], [-29, 68, 10], [35, 123, 5], [2, 176, 3]], 345, 28, true);
  addBough([[2, 113, 2], [-13, 167, 7], [34, 218, -5], [8, 286, -10]], 335, 20, true);
  for (const [curve, count, spread, forks] of limbs) {
    addBough(curve, count, spread, true);
    for (let fork = 0; fork < forks; fork += 1) {
      const t = .30 + .65 * (fork + random() * .87) / forks;
      const base = loginBezier(curve, t);
      const tip = curve[3];
      const side = Math.sign(tip[0] - base[0]);
      const dx = side * (19 + random() * 52);
      const dy = (fork % 4 === 1 ? -11 : 19) + random() * 49;
      const dz = (random() - .5) * 88;
      const [x, y, z] = base;
      const end = [x + dx, y + dy, z + dz];
      const twig = [base, [x + dx * .39, y + dy * .14, z + dz * .26],
        [x + dx * .76, y + dy * .77, z + dz * .59], end];
      addBough(twig, 35, 6 + random() * 4, true);
      const [tx, ty, tz] = loginBezier(twig, .62);
      const split = [tx - dx * .48, ty + 26 + random() * 32, tz - dz * .47];
      addBough([[tx, ty, tz], [tx - dx * .13, ty + 7, tz], [split[0], ty + 19, split[2]], split], 19, 7, false);
      for (let point = 0; point < 38; point += 1) {
        const position = loginBezier(twig, .61 + random() * .39);
        addParticle(position, 10 + random() * 22);
      }
      for (let point = 0; point < 13; point += 1) addParticle(split, 9 + random() * 16);
    }
  }

  for (let root = 0; root < 7; root += 1) {
    const angle = root / 7 * loginCircle;
    const x = Math.cos(angle) * (89 + random() * 69);
    const z = Math.sin(angle) * (67 + random() * 48);
    addBough([[0, 3, 0], [x * .28, -7, z * .25], [x * .69, -3, z * .68], [x, -12, z]], 51, 8, true);
  }

  // Fill gaps around the existing boughs without shifting their seeded silhouettes.
  const original = groups.flatMap(({ points }) => points);
  const addedCount = Math.round(original.length * (loginDensity - 1));
  for (let index = 0; index < addedCount; index += 1) {
    const point = original[Math.floor(index * original.length / addedCount)];
    addParticle([point.treeX, point.treeY, point.treeZ], 3.6 + random() * 3.5,
      Math.abs(point.treeX) < 36 && point.treeY < 198);
  }

  // Shuffle within each style so density limits keep each part of both silhouettes.
  for (const { points } of groups) {
    for (let index = points.length - 1; index > 0; index -= 1) {
      const other = Math.floor(random() * (index + 1));
      [points[index], points[other]] = [points[other], points[index]];
    }
  }

  const sky = [
    { count: 474, colors: ["#789ade", "#686ebc", "#a482cd"], opacity: .20, depth: .013, size: .74 },
    { count: 182, colors: ["#92bcff", "#b7a0f5", "#8bcbeb"], opacity: .41, depth: .027, size: 1.28 },
    { count: 39, colors: ["#dbf6ff", "#a5c5ff", "#dae0ff"], opacity: .77, depth: .054, size: 2.12 },
  ].map(({ count, colors, opacity, depth, size }) => ({
    opacity, depth, colors,
    stars: Array.from({ length: Math.round(count * loginDensity) }, (_, index) => {
      const x = random();
      const lane = .17 + .39 * x + (random() - .5) * .40;
      return {
        x, y: random() < .46 ? loginUnit(lane) : random(), color: Math.floor(random() * colors.length),
        size: size * (.29 + random() ** 1.6 * .71), phase: random() * loginCircle, backdrop: index % 5 < 2,
      };
    }),
  }));

  const water = [
    { count: 300, color: "#294f89", alpha: .37, size: 2.6 },
    { count: 254, color: "#397ed4", alpha: .43, size: 3.1 },
    { count: 177, color: "#68c8ff", alpha: .49, size: 2.1 },
  ].map(({ count, color, alpha, size }) => ({
    color, alpha,
    points: Array.from({ length: count }, () => {
      const x = (random() - .5) * (random() < .75 ? 650 : 1030);
      const z = (random() - .54) * 478;
      return {
        x, z, radius: Math.hypot(x, z), width: .45 + random() ** 2 * size,
        phase: random() * loginCircle,
      };
    }),
  }));
  const crests = Array.from({ length: 9 }, () => Array.from({ length: 56 }, (_, step) => {
    const angle = step / 55 * loginCircle;
    return { cos: Math.cos(angle), sin: Math.sin(angle), gap: random() < .09 };
  }));

  return { groups, vertices, edges, faces, sky, water, crests };
}

function createLoginGlow(colors) {
  const image = document.createElement("canvas");
  image.width = image.height = 128;
  const context = image.getContext("2d");
  const gradient = context.createRadialGradient(64, 64, 0, 64, 64, 64);
  gradient.addColorStop(0, colors[0]);
  gradient.addColorStop(.28, colors[1]);
  gradient.addColorStop(1, colors[2]);
  context.fillStyle = gradient;
  context.fillRect(0, 0, 128, 128);
  return image;
}

function createLoginInscription() {
  const mask = document.createElement("canvas");
  mask.width = 440;
  mask.height = 94;
  const ink = mask.getContext("2d", { willReadFrequently: true });
  const text = "自由编程协会";
  ink.font = '700 67px "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", system-ui, sans-serif';
  ink.textAlign = "center";
  ink.textBaseline = "middle";
  ink.fillText(text, mask.width / 2, mask.height / 2);

  const coordinates = [[], []];
  const scale = 212 / Math.max(1, ink.measureText(text).width);
  const { data } = ink.getImageData(0, 0, mask.width, mask.height);
  for (let y = 1; y < mask.height; y += 3) {
    for (let x = 1; x < mask.width; x += 3) {
      const opacity = data[(y * mask.width + x) * 4 + 3];
      if (opacity < 62) continue;
      coordinates[Number(opacity > 201)].push([
        (x - mask.width * .5) * scale, (mask.height * .5 - y) * scale + 3,
      ]);
    }
  }
  return coordinates;
}

function paintLoginGlow(context, image, x, y, radiusX, radiusY, alpha) {
  context.globalAlpha = alpha;
  context.drawImage(image, x - radiusX, y - radiusY, radiusX * 2, radiusY * 2);
}

function updateLoginBursts(bursts, time) {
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

function scatterLoginPoint(x, y, { bursts, position }, weight = 1) {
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

function scatterLoginStar(x, y, box, interaction, depth) {
  const { left, top, scale } = box;
  const position = scatterLoginPoint((x - left) / scale, (y - top) / scale, interaction, .43 + depth * 5);
  position[0] = left + position[0] * scale;
  position[1] = top + position[1] * scale;
  return position;
}

function advanceLoginVoid(hole, box, now) {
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

function bendLoginPoint(x, y, centerX, centerY, scale, hole, seed) {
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

function bendLoginScenePoint(x, y, box, hole, seed) {
  return bendLoginPoint(x, y, hole.sceneX, hole.sceneY, box.scale, hole, seed);
}

function trailLoginPoint(hole, x, y, scale, width) {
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

function paintLoginRipples(context, bursts, box, now) {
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

function paintLoginVoid(context, hole, corona) {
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

function paintLoginSky(context, layers, box, time, pointerX, pointerY, glow, haze, interaction) {
  const { width, height, ratioX, ratioY, scale, top } = box;
  const { hole } = interaction;
  const floor = Math.min(height, top + loginRootY * scale);
  context.setTransform(ratioX, 0, 0, ratioY, 0, 0);
  paintLoginGlow(context, haze, width * .37 - pointerX * .018, floor * .43 - pointerY * .015,
    width * .62, floor * .51, .63);
  const scattering = interaction.bursts.length > 0;
  const stride = width < 540 ? 2 : 1;
  for (const { stars, colors, opacity, depth } of layers) {
    const shiftX = depth * pointerX;
    const shiftY = depth * pointerY;
    for (let tint = 0; tint < colors.length; tint += 1) {
      context.fillStyle = colors[tint];
      context.globalAlpha = opacity * (.91 + Math.sin(time * .59 + tint * 2) * .09);
      context.beginPath();
      for (let index = 0; index < stars.length; index += stride) {
        const star = stars[index];
        if (star.color !== tint) continue;
        const flicker = .78 + .22 * Math.sin(time * 1.16 + star.phase);
        let dot = star.size * flicker;
        let x = star.x * width + shiftX;
        let y = star.y * (star.backdrop ? height : floor) + shiftY;
        if (scattering) [x, y] = scatterLoginStar(x, y, box, interaction, depth);
        if (hole) {
          const point = bendLoginPoint(x, y, hole.x, hole.y, 1, hole, star.phase / loginCircle);
          if (point[2] < .035) continue;
          [x, y] = point;
          dot *= point[2];
          if (index % 13 === 0) trailLoginPoint(hole, x, y, 1, 3 + star.size * 3);
        }
        context.rect(x, y, dot, dot);
      }
      context.fill();
    }
  }

  const near = layers[2].stars;
  for (let index = 0; index < near.length; index += 3 * stride) {
    const star = near[index];
    let shimmer = .78 + .22 * Math.sin(time * 1.4 + star.phase);
    let x = star.x * width + pointerX * .054;
    let y = star.y * (star.backdrop ? height : floor) + pointerY * .054;
    if (scattering) [x, y] = scatterLoginStar(x, y, box, interaction, .054);
    if (hole) {
      const point = bendLoginPoint(x, y, hole.x, hole.y, 1, hole, star.phase / loginCircle);
      if (point[2] < .035) continue;
      [x, y] = point;
      shimmer *= point[2];
    }
    paintLoginGlow(context, glow, x, y, star.size * 5, star.size * 5, .29 * shimmer);
    if (star.size < 1.55) continue;
    context.fillStyle = "#b7d8ff";
    context.globalAlpha = .32 * shimmer;
    context.beginPath();
    context.rect(x - 2.4, y + .21, 5.2, .47);
    context.rect(x + .21, y - 2.4, .47, 5.2);
    context.fill();
  }
}

function loginCodeFalloff(x, y, radiusSquared) {
  return Math.max(0, 1 - (x * x + y * y) / radiusSquared) ** 2;
}

function paintLoginCodeMarks(context, time, now, scale, compact, { pointer, bursts, hole }) {
  const visibility = 1 - (hole?.unlit ?? 0);
  if (visibility < .02) return;
  const radiusSquared = (42 / scale) ** 2;
  const hoverTime = loginUnit((now - pointer.movedAt) / loginCodeHoverDuration);
  const hover = hoverTime < 1 ? (1 - hoverTime) ** 2 * Math.cos(hoverTime * Math.PI * 1.5) : 0;
  context.textAlign = "center";
  context.textBaseline = "middle";
  for (const [mark, x, y, size, opacity, mobile] of loginCodeMarks) {
    if (compact && !mobile) continue;
    const sway = time * .44 + x * .03;
    const markX = x + Math.sin(sway) * 8;
    const markY = y + Math.cos(sway * .72) * 5.5;
    const hoverGain = hover && hover * loginCodeFalloff(markX - pointer.x, markY - pointer.y, radiusSquared) * 8;
    let shiftX = pointer.dx * hoverGain;
    let shiftY = pointer.dy * hoverGain;
    for (const burst of bursts) {
      const dx = markX - burst.x;
      const dy = markY - burst.y;
      const falloff = loginCodeFalloff(dx, dy, radiusSquared);
      if (!falloff) continue;
      const shake = burst.power * Math.cos((now - burst.start) * 19) * falloff * 10;
      shiftX += burst.codeX * shake;
      shiftY += burst.codeY * shake;
    }
    const cap = 10 / (Math.max(10, Math.abs(shiftX) + Math.abs(shiftY)) * scale);
    const minSize = (mark === "{}" ? 11 : 8.5) / scale;
    context.font = (mark === "{}" ? "600 " : "400 ") + Math.max(minSize, size)
      + "px ui-monospace, 'Cascadia Code', Consolas, monospace";
    context.fillStyle = mark === "{}" ? "#82c2ee" : "#7d9bbb";
    context.globalAlpha = visibility * opacity * (.9 + .10 * Math.sin(sway + 1.2));
    context.fillText(mark, markX + shiftX * cap, markY + shiftY * cap);
  }
}

function loginWaterHeight(x, z, radius, time) {
  const swell = Math.sin(radius * .137 - time * 4.7);
  const cross = Math.sin(x * .038 + z * .044 + time * 2.12);
  const chop = Math.sin(x * .023 - z * .056 - time * 1.67);
  return (22 * swell * (.74 + .26 * swell * swell) + 10 * cross + 4.5 * chop) / (1 + radius * .0105);
}

function loginReflectedWaterY(x, depth, centerX, horizon, time) {
  const perspective = 1 + depth / loginWaterEye;
  const worldX = (x - centerX) / perspective;
  const z = loginLens * (1 - 1 / perspective);
  const height = loginWaterHeight(worldX, z, Math.hypot(worldX, z), time);
  return horizon + depth - height * perspective * .73;
}

function paintLoginWater(context, geometry, time, strength, compact, centerX, box, hole) {
  const stride = compact ? 2 : 1;
  for (const { points, color, alpha } of geometry.water) {
    context.fillStyle = color;
    context.globalAlpha = alpha * strength;
    context.beginPath();
    for (let index = 0; index < points.length; index += stride) {
      const { x, z, radius, width, phase } = points[index];
      const height = loginWaterHeight(x, z, radius, time);
      const perspective = loginLens / (loginLens - z);
      const shimmer = .52 + .48 * Math.sin(phase + time * 1.71) ** 2;
      let pointX = centerX + x * perspective;
      let pointY = loginRootY + (loginWaterEye - height) * perspective - loginWaterEye;
      let visibility = 1;
      if (hole) {
        const point = bendLoginScenePoint(pointX, pointY, box, hole, phase / loginCircle);
        if (point[2] < .035) continue;
        [pointX, pointY, visibility] = point;
      }
      context.rect(pointX, pointY, width * perspective * shimmer * visibility,
        (.44 + shimmer * .41) * perspective * visibility);
    }
    context.fill();
  }

  const crestStrength = strength * (1 - (hole?.unlit ?? 0));
  if (crestStrength < .01) return;
  const travel = time * 4.7 / loginCircle + .22;
  const orbit = travel % 1;
  const crestCount = geometry.crests.length;
  const shift = Math.floor(travel) % crestCount;
  const spacing = loginCircle / .137;
  for (let index = 0; index < crestCount; index += 1) {
    const radius = (index + orbit) * spacing;
    const fade = loginUnit(radius / 22) * loginUnit(1 - radius / 423);
    if (fade <= 0) continue;
    let connected = false;
    context.beginPath();
    const ring = geometry.crests[(index - shift + crestCount) % crestCount];
    for (let step = 0; step < ring.length; step += stride) {
      const node = ring[step];
      const x = node.cos * radius;
      const z = node.sin * radius;
      if (node.gap || z > 216 || z < -270) {
        connected = false;
        continue;
      }
      const height = loginWaterHeight(x, z, radius, time);
      const perspective = loginLens / (loginLens - z);
      const projectedX = centerX + x * perspective;
      const projectedY = loginRootY + (loginWaterEye - height) * perspective - loginWaterEye;
      if (connected) context.lineTo(projectedX, projectedY);
      else context.moveTo(projectedX, projectedY);
      connected = true;
    }
    context.strokeStyle = "#3d9cff";
    context.globalAlpha = crestStrength * fade * .18;
    context.lineWidth = 5.4;
    context.stroke();
    context.strokeStyle = "#6bc7ff";
    context.globalAlpha = crestStrength * fade * .71;
    context.lineWidth = 1.32;
    context.stroke();
  }
}

function loginPointerInfluence(dx, dy, strength, cubeMix) {
  const radius = 93;
  const influence = Math.max(0, 1 - (dx * dx + dy * dy) / (radius * radius));
  return influence * influence * strength * (.52 - .28 * cubeMix);
}

function projectLoginCubePoint(x, y, z, camera, projection) {
  const { cubeSin, cubeCos, pitchSin, pitchCos, centerX, offsetY, cubeBob } = camera;
  const depth = z * cubeCos - x * cubeSin;
  const turnedY = y * pitchCos - depth * pitchSin;
  const turnedZ = y * pitchSin + depth * pitchCos;
  const perspective = loginLens / (loginLens - turnedZ);
  projection[0] = centerX + (x * cubeCos + z * cubeSin) * perspective;
  projection[1] = loginRootY - loginCubeY + offsetY + cubeBob - turnedY * perspective;
  projection[2] = turnedZ;
  return projection;
}

function appendLoginCubeFieldSegment(context, box, hole, seed, x1, y1, x2, y2) {
  const point = bendLoginScenePoint(x1, y1, box, hole, seed);
  if (point[2] < .035) return;
  const [startX, startY, startSize] = point;
  bendLoginScenePoint(x2, y2, box, hole, seed);
  if (point[2] < .035) return;
  const dx = point[0] - startX;
  const dy = point[1] - startY;
  if (dx * dx + dy * dy > hole.maxSegmentSquared) return;
  const inset = (1 - Math.min(startSize, point[2])) * .43;
  context.moveTo(startX + dx * inset, startY + dy * inset);
  context.lineTo(point[0] - dx * inset, point[1] - dy * inset);
}

function paintLoginCubeReflection(context, corners, edges, camera, time, strength, box, hole) {
  const horizon = loginRootY + camera.offsetY * .33;
  const glaze = context.createLinearGradient(0, horizon, 0, horizon + 66);
  glaze.addColorStop(0, "#4389ff0d");
  glaze.addColorStop(.19, "#64b6ff72");
  glaze.addColorStop(.59, "#4179e94a");
  glaze.addColorStop(1, "#305fff00");

  context.beginPath();
  for (const [start, end] of edges) {
    // The Y bit is clear for all corners on the lower face.
    if ((start | end) & 2) continue;
    const [ax, ay] = corners[start];
    const [bx, by] = corners[end];
    for (let section = 0; section < 12; section += 1) {
      if ((section + 2 * start) % 5 === 2) continue;
      let firstX = 0;
      let firstY = 0;
      for (let tip = 0; tip <= 1; tip += 1) {
        const length = .88 - (hole?.fragments ?? 0) * .38;
        const fraction = (section + tip * length) / 12;
        const x = loginMix(ax, bx, fraction);
        const depth = (horizon - loginMix(ay, by, fraction)) * .43;
        const wave = Math.sin(depth * .29 + x * .056 - time * 2.1);
        const reflectedX = loginMix(camera.centerX, x, .91) + wave * (2.5 + depth * .13);
        const reflectedY = loginReflectedWaterY(reflectedX, Math.max(0, depth), camera.centerX, horizon, time);
        if (tip === 0) {
          firstX = reflectedX;
          firstY = reflectedY;
          if (!hole) context.moveTo(firstX, firstY);
        } else if (hole) {
          const seed = (start * .226 + end * .114 + section * .618) % 1;
          appendLoginCubeFieldSegment(context, box, hole, seed, firstX, firstY, reflectedX, reflectedY);
        } else {
          context.lineTo(reflectedX, reflectedY);
        }
      }
    }
  }
  const pulled = hole?.unlit ?? 0;
  context.strokeStyle = glaze;
  context.lineWidth = 5.2;
  context.globalAlpha = strength * .31 * (1 - pulled);
  context.stroke();
  context.lineWidth = 1.3;
  context.globalAlpha = strength * .75 * (1 - pulled);
  context.stroke();
  if (pulled > 0) {
    context.strokeStyle = "#5596ed";
    context.lineWidth = 1.4;
    context.globalAlpha = strength * pulled * .38;
    context.stroke();
  }
}

function traceLoginCubeFieldFace(context, corners, face, box, hole, seed) {
  let visibility = 1;
  let firstX;
  let firstY;
  let lastX;
  let lastY;
  for (let edge = 0; edge < face.length; edge += 1) {
    const a = corners[face[edge]];
    const b = corners[face[(edge + 1) % face.length]];
    for (let step = 0; step < 6; step += 1) {
      const t = step / 6;
      const [x, y, size] = bendLoginScenePoint(loginMix(a[0], b[0], t), loginMix(a[1], b[1], t), box, hole, seed);
      if (size < .035) return 0;
      if (lastX === undefined) {
        firstX = x;
        firstY = y;
        context.moveTo(x, y);
      } else {
        if ((x - lastX) ** 2 + (y - lastY) ** 2 > hole.maxSegmentSquared) return 0;
        context.lineTo(x, y);
      }
      visibility = Math.min(visibility, size);
      lastX = x;
      lastY = y;
    }
  }
  if ((firstX - lastX) ** 2 + (firstY - lastY) ** 2 > hole.maxSegmentSquared) return 0;
  context.closePath();
  return visibility;
}

function paintLoginCubeFieldFace(context, corners, face, strength, box, hole) {
  const seed = (face[0] * .351 + face[1] * .264 + face[2] * .187) % 1;
  const fragments = loginEase(loginUnit(hole.fragments * 2.6));
  if (fragments < 1) {
    context.beginPath();
    const visibility = traceLoginCubeFieldFace(context, corners, face, box, hole, seed);
    if (visibility > 0) {
      context.globalAlpha = strength * (1 - fragments) * visibility;
      context.fill();
    }
  }
  if (fragments <= 0) return;
  const a = corners[face[0]];
  const b = corners[face[1]];
  const c = corners[face[2]];
  const d = corners[face[3]];
  context.beginPath();
  for (let row = 1; row < 6; row += 1) {
    const t = row / 6;
    const leftX = loginMix(a[0], d[0], t);
    const leftY = loginMix(a[1], d[1], t);
    const rightX = loginMix(b[0], c[0], t);
    const rightY = loginMix(b[1], c[1], t);
    for (let column = 1; column < 6; column += 1) {
      const width = column / 6;
      const point = bendLoginScenePoint(loginMix(leftX, rightX, width), loginMix(leftY, rightY, width),
        box, hole, (seed + row * .348 + column * .618) % 1);
      if (point[2] < .035) continue;
      const size = 3.4 * point[2];
      context.rect(point[0] - size * .5, point[1] - size * .5, size, size);
    }
  }
  context.globalAlpha = strength * fragments * 2;
  context.fill();
}

function traceLoginCubeEdge(context, a, b, light, box, hole, seed) {
  let lastX;
  let lastY;
  const gap = (hole?.fragments ?? 0) * .3;
  for (let step = 0; step <= 12; step += 1) {
    const t = step / 12;
    let x = loginMix(a[0], b[0], t);
    let y = loginMix(a[1], b[1], t);
    if (light.strength > .02) {
      const dx = x - light.x;
      const dy = y - light.y;
      const influence = loginPointerInfluence(dx, dy, light.strength, 1);
      x += (dx - dy * .72) * influence;
      y += (dy + dx * .72) * influence;
    }
    if (!hole) {
      context.lineTo(x, y);
    } else if (step > 0) {
      appendLoginCubeFieldSegment(context, box, hole, (seed + step * .618) % 1,
        loginMix(lastX, x, gap), loginMix(lastY, y, gap), loginMix(x, lastX, gap), loginMix(y, lastY, gap));
    }
    lastX = x;
    lastY = y;
  }
}

function paintLoginCube(context, geometry, camera, light, time, strength, box, hole) {
  if (strength <= 0) return;
  const corners = geometry.vertices.map(([x, y, z]) => projectLoginCubePoint(x, y, z, camera, []));
  const nearest = Math.max(...corners.map((corner) => corner[2]));

  paintLoginCubeReflection(context, corners, geometry.edges, camera, time, strength, box, hole);
  context.fillStyle = "#4b84df";
  for (const face of geometry.faces) {
    const [a, b, c] = face.map((index) => corners[index]);
    const orientation = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
    if (orientation < 0) continue;
    const highlight = strength * (orientation > 20_000 ? .059 : .024);
    if (hole) {
      paintLoginCubeFieldFace(context, corners, face, highlight, box, hole);
      continue;
    }
    context.globalAlpha = highlight;
    context.beginPath();
    context.moveTo(a[0], a[1]);
    for (const index of face.slice(1)) context.lineTo(corners[index][0], corners[index][1]);
    context.closePath();
    context.fill();
  }

  context.lineJoin = "round";
  context.lineCap = "round";
  for (const [start, end] of geometry.edges) {
    const a = corners[start];
    const b = corners[end];
    const brightness = (.36 + .64 * loginUnit((Math.max(a[2], b[2]) + nearest) / (2 * nearest)))
      * (.92 + .08 * Math.sin(time * 1.62 + (start + end) * 1.41));
    context.beginPath();
    if (light.strength > .02 || hole) {
      // Sample the edge in camera space so nearby particles and their seam bend together.
      traceLoginCubeEdge(context, a, b, light, box, hole, (start * .351 + end * .264) % 1);
    } else {
      context.moveTo(a[0], a[1]);
      context.lineTo(b[0], b[1]);
    }
    context.strokeStyle = "#3265ff";
    context.lineWidth = 10;
    context.globalAlpha = strength * brightness * .25;
    context.stroke();
    context.strokeStyle = "#61bbff";
    context.lineWidth = 3.2;
    context.globalAlpha = strength * brightness * .49;
    context.stroke();
    context.strokeStyle = "#baddff";
    context.lineWidth = 1.1;
    context.globalAlpha = strength * brightness * .73;
    context.stroke();
  }
}

function paintLoginParticles(context, groups, box, scene, camera, glints, buffers) {
  const { time, opening, cubeMix, cubeShape, scatter, fixed, light, interaction } = scene;
  const { treeSin, treeCos, cubeSin, cubeCos, pitchSin, pitchCos, centerX, offsetY, cubeBob } = camera;
  const openingDone = opening >= 1;
  const density = box.scale < .47 ? .52 : .89;
  const sizeBoost = box.scale < .47 ? 1.37 : 1;
  const drift = fixed ? 0 : Math.sin(time * .81);
  const reflectionDepth = .12 + cubeMix * .115;
  const deform = light.strength > .02;
  const { hole } = interaction;
  const reflectionVisibility = 1 - (hole?.unlit ?? 0);
  const scattering = interaction.bursts.length > 0;
  const cubeCenterCorrection = cubeShape ? (1 - scatter) * loginCubeY : 0;
  const bob = cubeShape ? cubeBob * (1 - scatter) : 0;
  let reflected = 0;
  let gleaming = 0;

  for (const { color, opacity, size, hue, points } of groups) {
    const count = Math.round(points.length * density);
    const pulse = fixed ? 1 : .87 + Math.sin(time * 1.57 + hue * .98 + size) * .11;
    context.fillStyle = color;
    context.globalAlpha = opacity * pulse * (.44 + .56 * Math.min(1, opening * 2.9));
    context.beginPath();
    for (let index = 0; index < count; index += 1) {
      const point = points[index];
      let x;
      let y;
      let z;
      if (cubeShape) {
        const cubeDepth = point.cubeZ * cubeCos - point.cubeX * cubeSin;
        x = point.cubeX * cubeCos + point.cubeZ * cubeSin;
        y = point.cubeY * pitchCos - cubeDepth * pitchSin + loginCubeY;
        z = point.cubeY * pitchSin + cubeDepth * pitchCos;
      } else {
        const entry = openingDone ? 1 : loginUnit((opening - point.delay) * 2.31);
        const lift = openingDone ? 1 : 1 - (1 - entry) ** 2.7;
        const treeX = loginMix(point.originX, point.treeX, lift)
          + point.curl * entry * (1 - entry) + point.sway * drift * 4;
        const treeZ = loginMix(point.originZ, point.treeZ, lift);
        x = treeX * treeCos + treeZ * treeSin;
        y = loginMix(point.originY, point.treeY, lift);
        z = treeZ * treeCos - treeX * treeSin;
      }
      if (scatter > 0) {
        x = loginMix(x, point.scatterX + point.curl * scatter * .30, scatter);
        y = loginMix(y, point.scatterY + point.sway * scatter * 28, scatter);
        z = loginMix(z, point.scatterZ, scatter);
      }

      const perspective = loginLens / (loginLens - z);
      let particleX = centerX + x * perspective;
      let particleY = loginRootY + offsetY + bob - y * perspective - (1 - perspective) * cubeCenterCorrection;
      if (deform) {
        const dx = particleX - light.x;
        const dy = particleY - light.y;
        const influence = loginPointerInfluence(dx, dy, light.strength, cubeMix);
        particleX += (dx - dy * .72) * influence;
        particleY += (dy + dx * .72) * influence;
      }
      if (scattering) [particleX, particleY] = scatterLoginPoint(particleX, particleY, interaction);
      const nearInscription = cubeShape && scatter < .13 && Math.abs(point.cubeX) < 110
        && Math.abs(point.cubeY - 3) < 21 && point.cubeZ > loginCubeSide - 4;
      let dot = size * sizeBoost * perspective * (nearInscription ? .57 : 1);

      if (reflectionVisibility > .02 && index % 8 === 0 && hue > 1 && y > 7 && reflected < buffers.reflection.length) {
        const depth = y * reflectionDepth;
        const distortion = depth * .52 * Math.sin(time * 1.85 + y * .15 + z * .034);
        const reflectedX = particleX + distortion;
        buffers.reflection[reflected++] = reflectedX;
        buffers.reflection[reflected++] = loginReflectedWaterY(reflectedX, depth, centerX,
          loginRootY + offsetY * .33, time);
        buffers.reflection[reflected++] = dot * 1.6;
      }
      if (hole) {
        const position = bendLoginScenePoint(particleX, particleY, box, hole, point.sway + .5);
        if (position[2] < .035) continue;
        [particleX, particleY] = position;
        dot *= position[2];
        if (hue >= 4 && index % 8 === 0) trailLoginPoint(hole,
          box.left + particleX * box.scale, box.top + particleY * box.scale, box.scale, dot * 5.5);
      }
      context.rect(particleX - dot * .5, particleY - dot * .5, dot, dot);
      if (index % 11 === 0 && hue >= 5 && !nearInscription && gleaming < buffers.glints.length) {
        const distance = Math.abs(particleX - light.x) + Math.abs(particleY - light.y);
        const shine = 1 + loginUnit(1 - distance / 126) * light.strength * .72;
        buffers.glints[gleaming++] = particleX;
        buffers.glints[gleaming++] = particleY;
        buffers.glints[gleaming++] = dot * 5.3 * shine;
        buffers.glints[gleaming++] = fixed ? .57 : .38 + .37 * Math.sin(index * 1.96 + time * 2.4) ** 2;
      }
    }
    context.fill();
  }

  context.fillStyle = "#286df4";
  context.globalAlpha = .31 * (.45 + .55 * opening) * (1 - scatter * .85) * reflectionVisibility;
  context.beginPath();
  for (let index = 0; index < reflected; index += 3) {
    const size = buffers.reflection[index + 2];
    context.rect(buffers.reflection[index], buffers.reflection[index + 1], size, size * .31);
  }
  context.fill();

  for (let index = 0; index < gleaming; index += 4) {
    const x = buffers.glints[index];
    const y = buffers.glints[index + 1];
    const radius = buffers.glints[index + 2];
    paintLoginGlow(context, glints, x, y, radius, radius, buffers.glints[index + 3]);
  }
}

function paintLoginInscription(context, inscription, projection, box, camera, light, strength, interaction) {
  if (strength <= 0) return;
  const faceDepth = loginCubeSide + .8;
  const facing = camera.pitchCos * camera.cubeCos;
  const front = loginUnit((facing - faceDepth / loginLens) / .38);
  if (!front) return;
  const dot = box.scale < .47 ? 1.77 : 1.36;
  const { hole, bursts } = interaction;
  for (let level = 0; level < inscription.length; level += 1) {
    context.fillStyle = level === 0 ? "#6cbfff" : "#dafbff";
    context.globalAlpha = front * strength * (level === 0 ? .65 : .97);
    context.beginPath();
    for (const [u, v] of inscription[level]) {
      projectLoginCubePoint(u, v, faceDepth, camera, projection);
      let [x, y, z] = projection;
      if (light.strength > .02) {
        const dx = x - light.x;
        const dy = y - light.y;
        const influence = loginPointerInfluence(dx, dy, light.strength, 1);
        x += (dx - dy * .72) * influence;
        y += (dy + dx * .72) * influence;
      }
      if (bursts.length) [x, y] = scatterLoginPoint(x, y, interaction, .26);
      let size = dot * loginLens / (loginLens - z);
      if (hole) {
        const seed = Math.abs(u * .127 + v * .419);
        const point = bendLoginScenePoint(x, y, box, hole, seed - Math.floor(seed));
        if (point[2] < .035) continue;
        [x, y] = point;
        size *= point[2];
      }
      context.rect(x - size * .5, y - size * .5, size, size);
    }
    context.fill();
  }
}

export function setupLoginScene() {
  const page = document.body;
  const stage = document.getElementById("login-background");
  const art = document.querySelector(".login-art-area");
  const cursorGlow = document.querySelector(".login-cursor-glow");
  const canvas = stage.querySelector("canvas");
  const context = canvas.getContext("2d");
  if (!context) return;

  const introBrand = document.querySelector(".login-header .brand");
  const panel = document.querySelector(".login-panel");
  const motion = window.matchMedia("(prefers-reduced-motion: no-preference)");
  const mouse = window.matchMedia("(any-hover: hover) and (any-pointer: fine)");
  const compact = window.matchMedia("(max-width: 760px)");
  const geometry = createLoginGeometry();
  const inscription = createLoginInscription();
  const glow = createLoginGlow(["#c6fbffca", "#368bff7a", "#1840ff00"]);
  const haze = createLoginGlow(["#3051a267", "#17296842", "#080b2000"]);
  const skyHaze = createLoginGlow(["#382f6845", "#1825503b", "#080b2000"]);
  const glints = createLoginGlow(["#e4ffffe4", "#559bff60", "#1f5bff00"]);
  const corona = createLoginGlow(["#91ddffb5", "#486aff70", "#0b1dff00"]);
  const buffers = { reflection: new Float32Array(3000), glints: new Float32Array(272), inscription: [0, 0, 0] };
  const light = { x: loginRootX, y: loginRootY, targetX: loginRootX, targetY: loginRootY, strength: 0, active: false };
  const pointer = { x: 0, y: 0, dx: 0, dy: 0, movedAt: -Infinity, active: false };
  const interaction = { bursts: [], position: [0, 0], pointer, hole: null };
  const voidPoint = [0, 0, 0];
  const voidTrails = new Float32Array(960);

  let visible = false;
  let activePage = true;
  let openingPending = motion.matches;
  let togglePending = false;
  let cube = false;
  let transitionStart = null;
  let openingStart = -loginOpeningDuration;
  let pendingPaint = true;
  let frame = 0;
  let elapsed = 0;
  let lastPaint = null;
  let burstSpin = .29;
  let press = null;
  let box;
  let cursorPosition;

  function drawScene(now) {
    const { scale, ratioX, ratioY, left, top } = box;
    const { hole } = interaction;
    const surface = 1 - (hole?.unlit ?? 0);
    const fixed = !motion.matches;
    const time = fixed ? 0 : elapsed;
    const opening = fixed ? 1 : loginUnit((elapsed - openingStart - .10) / 1.48);
    let cubeMix = Number(cube);
    let cubeShape = cube;
    let scatter = 0;
    let reveal = cubeMix;
    if (transitionStart !== null) {
      const transitionElapsed = elapsed - transitionStart;
      const outbound = loginEase(loginUnit(transitionElapsed / loginScatterDuration));
      const inbound = loginEase(loginUnit((transitionElapsed - loginScatterDuration)
        / (loginMorphDuration - loginScatterDuration)));
      scatter = outbound * (1 - inbound);
      // Switch the source geometry at maximum dispersion, when only the shared cloud is visible.
      cubeShape = transitionElapsed < loginScatterDuration ? !cube : cube;
      cubeMix = cube ? inbound : 1 - inbound;
      reveal = cube ? loginEase(loginUnit((inbound - .85) / .15))
        : 1 - loginEase(loginUnit(outbound * 2.75));
    }

    const pointerX = (light.x - loginRootX) * light.strength;
    const pointerY = (light.y - (loginRootY - loginCubeY)) * light.strength;
    const treeAngle = fixed ? .018 : Math.sin(time * .34) * .037 + pointerX * .00047;
    const small = compact.matches;
    const cubeAngle = (small ? -.34 : -.53)
      + (fixed ? 0 : Math.sin(time * .94) * (small ? .14 : .226) + pointerX * .00043);
    const pitch = (small ? .262 : .30)
      + (fixed ? 0 : Math.sin(time * .67 + .9) * .096 + pointerY * .00032);
    const camera = {
      treeSin: Math.sin(treeAngle), treeCos: Math.cos(treeAngle),
      cubeSin: Math.sin(cubeAngle), cubeCos: Math.cos(cubeAngle),
      pitchSin: Math.sin(pitch), pitchCos: Math.cos(pitch),
      centerX: loginRootX + pointerX * .045,
      offsetY: pointerY * .022,
      cubeBob: fixed ? 0 : Math.sin(time * 1.21 + .2) * 8,
    };

    context.setTransform(1, 0, 0, 1, 0, 0);
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.globalCompositeOperation = "source-over";
    paintLoginSky(context, geometry.sky, box, time, pointerX, pointerY, glints, skyHaze, interaction);
    context.setTransform(scale * ratioX, 0, 0, scale * ratioY, left * ratioX, top * ratioY);
    paintLoginCodeMarks(context, time, now, scale, small, interaction);

    const strength = .25 + .75 * loginUnit(opening * 1.65);
    const floorX = loginMix(loginRootX, camera.centerX, .45);
    const floorLift = -loginWaterHeight(0, 0, 0, time) * .25;
    paintLoginGlow(context, haze, camera.centerX - 2, 246, 232, 203, strength * (1 - scatter * .65) * surface);
    paintLoginGlow(context, haze, floorX, loginRootY + 9, 413, 53, strength * .79 * surface);
    context.globalCompositeOperation = "lighter";
    if (hole && hole.releasedAt !== null) {
      const drift = loginUnit((now - hole.releasedAt - .65) / 1.15) * (1 - hole.home);
      paintLoginGlow(context, haze, floorX, loginRootY, 277, 87, drift * .60);
      paintLoginGlow(context, glow, floorX, loginRootY, 144, 12, drift * .26);
    }
    paintLoginWater(context, geometry, time, strength * (1 - scatter * .35), small, floorX, box, hole);
    paintLoginGlow(context, glow, floorX, loginRootY + floorLift, 103, 15,
      strength * (.53 - cubeMix * .28 - scatter * .16) * surface);
    paintLoginGlow(context, glow, floorX, loginRootY - 10, 55, 39, opening * (1 - cubeMix) * (1 - scatter) * .66 * surface);
    paintLoginGlow(context, haze, light.x, light.y, 110, 81, light.strength * .62 * surface);
    for (const burst of interaction.bursts) {
      const pulse = loginUnit((now - burst.start) / .48);
      if (pulse >= 1) continue;
      const radius = 29 + pulse * 57;
      paintLoginGlow(context, glow, burst.x, burst.y, radius, radius, burst.power * (1 - pulse) ** 2 * .29 * surface);
    }
    paintLoginCube(context, geometry, camera, light, time, reveal, box, hole);
    paintLoginParticles(context, geometry.groups, box, { time, opening, cubeMix, cubeShape, scatter, fixed, light, interaction },
      camera, glints, buffers);
    context.globalCompositeOperation = "source-over";
    paintLoginInscription(context, inscription, buffers.inscription, box, camera, light, reveal, interaction);
    if (interaction.bursts.length || hole) {
      context.setTransform(ratioX, 0, 0, ratioY, 0, 0);
      paintLoginRipples(context, interaction.bursts, box, now);
      if (hole) paintLoginVoid(context, hole, corona);
    }
    if (pendingPaint) art.classList.add("has-particle-scene");
    pendingPaint = false;
  }

  function canPaint() {
    return visible && activePage && !document.hidden && box !== undefined;
  }

  function startOpening() {
    openingStart = elapsed;
    openingPending = false;
    if (page.classList.contains("is-login-entering")) {
      page.classList.remove("is-login-entering");
      // A cached page can return before the previous entrance has finished.
      void introBrand.offsetWidth;
    }
    page.classList.add("is-login-entering");
  }

  const hint = document.querySelector(".login-gesture-hint");
  if (hint) {
    hint.hidden = false;
    hint.addEventListener("animationend", () => { hint.hidden = true; }, { once: true });
  }
  function startMorph() {
    if (hint) hint.hidden = true;
    cube = !cube;
    transitionStart = motion.matches ? elapsed : null;
    togglePending = false;
    pendingPaint = true;
  }

  function paintFrame(now) {
    frame = 0;
    if (!canPaint() || !motion.matches) return;
    if (cursorPosition) {
      const { x, y, inside } = cursorPosition;
      const bounds = inside ? panel.getBoundingClientRect() : null;
      if (bounds) {
        panel.style.setProperty("--login-light-x", `${x - bounds.left}px`);
        panel.style.setProperty("--login-light-y", `${y - bounds.top}px`);
      } else {
        cursorGlow.style.transform = `translate3d(${x}px, ${y}px, 0)`;
      }
      panel.classList.toggle("has-pointer-light", inside);
      cursorGlow.classList.toggle("is-active", !inside);
      cursorPosition = undefined;
    }
    const entering = elapsed - openingStart < loginOpeningDuration;
    const realTime = now / 1000;
    const { hole } = interaction;
    if (hole && hole.releasedAt !== null && realTime - hole.releasedAt >= loginVoidRelease) {
      interaction.hole = null;
      pendingPaint = true;
    }
    startHeldPress(realTime);
    const moving = entering || transitionStart !== null || light.active || light.strength > .012
      || interaction.hole || interaction.bursts.length > 0 || realTime - pointer.movedAt < loginCodeHoverDuration;
    const interval = moving && !compact.matches ? 16.5 : 32;
    if (lastPaint === null || pendingPaint || now - lastPaint >= interval) {
      elapsed += lastPaint === null ? 0 : Math.min(.068, (now - lastPaint) / 1000);
      lastPaint = now;
      light.x += (light.targetX - light.x) * .22;
      light.y += (light.targetY - light.y) * .22;
      light.strength += ((light.active ? 1 : 0) - light.strength) * .19;
      if (entering && elapsed - openingStart >= loginOpeningDuration) {
        page.classList.remove("is-login-entering");
        if (togglePending) startMorph();
      }
      if (transitionStart !== null && elapsed - transitionStart >= loginMorphDuration) transitionStart = null;
      updateLoginBursts(interaction.bursts, realTime);
      if (interaction.hole) advanceLoginVoid(interaction.hole, box, realTime);
      drawScene(realTime);
    }
    frame = requestAnimationFrame(paintFrame);
  }

  function sync() {
    page.classList.toggle("is-login-suspended", document.hidden || !activePage);
    if (!canPaint() || !motion.matches) {
      if (frame) cancelAnimationFrame(frame);
      frame = 0;
      lastPaint = null;
      if (light.strength || interaction.bursts.length || pointer.movedAt !== -Infinity || interaction.hole) pendingPaint = true;
      resetHover();
      light.strength = 0;
      interaction.bursts.length = 0;
      pointer.movedAt = -Infinity;
      if (canPaint() && pendingPaint) drawScene(performance.now() / 1000);
      return;
    }
    if (openingPending) startOpening();
    if (!frame) frame = requestAnimationFrame(paintFrame);
  }

  function resize() {
    const stageBounds = stage.getBoundingClientRect();
    const area = art.getBoundingClientRect();
    const { width, height } = stageBounds;
    if (!width || !height || !area.width || !area.height) return;
    const maxPixels = compact.matches ? 520_000 : 1_150_000;
    const maxRatio = compact.matches ? 1.4 : 1.7;
    const ratio = Math.min(window.devicePixelRatio || 1, maxRatio, Math.sqrt(maxPixels / (width * height)));
    const backingWidth = Math.max(1, Math.floor(width * ratio));
    const backingHeight = Math.max(1, Math.floor(height * ratio));
    if (canvas.width !== backingWidth) canvas.width = backingWidth;
    if (canvas.height !== backingHeight) canvas.height = backingHeight;
    const scale = Math.min(area.width / loginSceneWidth, area.height / loginSceneHeight);
    const insetX = (area.width - loginSceneWidth * scale) * .5;
    const insetY = (area.height - loginSceneHeight * scale) * .5;
    const left = area.left - stageBounds.left + insetX;
    const top = area.top - stageBounds.top + insetY;
    box = {
      width, height, scale, left, top,
      ratioX: canvas.width / width,
      ratioY: canvas.height / height,
      pageX: stageBounds.left + window.scrollX + left,
      pageY: stageBounds.top + window.scrollY + top,
    };
    resetHover();
    pendingPaint = true;
    sync();
  }

  function isBackground(target) {
    return target instanceof Element && !target.isContentEditable && !target.closest(
      '.login-panel, a, button, input, textarea, select, label, summary, [role="button"], [role="link"]');
  }

  function stopPointer() {
    pointer.active = false;
    light.active = false;
  }

  function resetPointer() {
    press = null;
    stopPointer();
    if (interaction.hole) {
      interaction.hole = null;
      pendingPaint = true;
    }
  }

  function hideCursorGlow() {
    cursorPosition = undefined;
    cursorGlow.classList.remove("is-active");
    panel.classList.remove("has-pointer-light");
  }

  function resetHover() {
    resetPointer();
    hideCursorGlow();
  }

  function movedBeyondTap(event) {
    const dx = event.clientX - press.x;
    const dy = event.clientY - press.y;
    return dx * dx + dy * dy > loginTapSlopSquared;
  }

  function startHeldPress(now) {
    if (!press?.canHold || interaction.hole || now - press.startedAt < loginVoidDelay) return;
    const { width, height } = box;
    const reach = Math.hypot(width, height);
    const radius = Math.max(23, Math.min(39, Math.min(width, height) * .048));
    const stageX = box.pageX - box.left;
    const stageY = box.pageY - box.top;
    const x = press.pageX - stageX;
    const y = press.pageY - stageY;
    const viewport = document.documentElement;
    const bounds = {
      left: Math.max(0, window.scrollX - stageX),
      right: Math.min(width, window.scrollX + viewport.clientWidth - stageX),
      top: Math.max(0, window.scrollY - stageY),
      bottom: Math.min(height, window.scrollY + viewport.clientHeight - stageY),
    };
    if (bounds.right <= bounds.left || bounds.bottom <= bounds.top) return;
    const visibleHeight = bounds.bottom - bounds.top;
    interaction.hole = {
      x, y, targetX: x, targetY: y, startedAt: now,
      releasedAt: null, age: 0, opacity: 0, inverseReach: 1 / reach, radius,
      gravity: visibleHeight * 4.9, bedScale: Math.min(1, visibleHeight / 225),
      bounds, point: voidPoint, trails: voidTrails, trailReachSquared: (radius * 3.65) ** 2,
    };
    press.held = true;
    pendingPaint = true;
  }

  const pointerOptions = { capture: true, passive: true };
  window.addEventListener("pointerdown", (event) => {
    if (press) {
      if (event.pointerType === "touch") resetPointer();
      return;
    }
    if (!event.isPrimary || event.button !== 0 || (event.pointerType !== "mouse" && event.pointerType !== "touch")
      || !motion.matches || !canPaint() || !isBackground(event.target)) return;
    press = {
      id: event.pointerId, x: event.clientX, y: event.clientY,
      pageX: event.pageX, pageY: event.pageY,
      startedAt: performance.now() / 1000, canHold: event.pointerType === "mouse" && mouse.matches, held: false,
    };
  }, pointerOptions);
  window.addEventListener("pointermove", (event) => {
    const background = isBackground(event.target);
    if (press?.id === event.pointerId) {
      if (event.pointerType === "mouse" && !(event.buttons & 1)) resetPointer();
      else if (press.held && interaction.hole && background) {
        interaction.hole.targetX = event.pageX - (box.pageX - box.left);
        interaction.hole.targetY = event.pageY - (box.pageY - box.top);
      } else if (!press.held && (!background || movedBeyondTap(event))) {
        press = null;
      } else if (!press.held) {
        press.pageX = event.pageX;
        press.pageY = event.pageY;
      }
    }
    if (event.pointerType !== "mouse" || !mouse.matches || !motion.matches || !canPaint()) return;
    if (document.hasFocus()) cursorPosition = { x: event.clientX, y: event.clientY, inside: panel.contains(event.target) };
    if (!background) {
      stopPointer();
      return;
    }
    const x = (event.pageX - box.pageX) / box.scale;
    const y = (event.pageY - box.pageY) / box.scale;
    if (pointer.active) {
      const dx = (x - pointer.x) * box.scale;
      const dy = (y - pointer.y) * box.scale;
      if (dx || dy) {
        const strength = 1 / Math.max(8, Math.hypot(dx, dy));
        pointer.dx = dx * strength;
        pointer.dy = dy * strength;
        pointer.movedAt = performance.now() / 1000;
      }
    }
    pointer.x = x;
    pointer.y = y;
    pointer.active = true;
    light.active = art.contains(event.target);
    if (light.active) {
      light.targetX = x;
      light.targetY = y;
      if (light.strength < .012) {
        light.x = x;
        light.y = y;
      }
    }
  }, pointerOptions);
  window.addEventListener("pointerup", (event) => {
    if (press?.id !== event.pointerId) return;
    if (event.button !== 0) {
      resetPointer();
      return;
    }
    const moved = movedBeyondTap(event);
    const start = performance.now() / 1000;
    const wasLong = press.canHold && start - press.startedAt >= loginVoidDelay;
    if (wasLong && !moved) startHeldPress(start);
    const { held } = press;
    press = null;
    if (held && interaction.hole) {
      interaction.hole.releasedAt = start;
      interaction.hole.releaseOpacity = interaction.hole.opacity;
      pendingPaint = true;
      return;
    }
    if (moved || wasLong || !motion.matches || !canPaint()) return;
    // Touch pointers can still target their original element after crossing into the panel.
    if (!isBackground(document.elementFromPoint(event.clientX, event.clientY))) return;
    const directed = event.pointerType === "mouse" && pointer.active
      && start - pointer.movedAt < loginCodeHoverDuration;
    const { bursts } = interaction;
    if (bursts.length >= loginBurstCount) bursts.shift();
    bursts.push({
      x: (event.pageX - box.pageX) / box.scale,
      y: (event.pageY - box.pageY) / box.scale,
      start,
      power: 0,
      spin: burstSpin,
      codeX: directed ? pointer.dx : .76,
      codeY: directed ? pointer.dy : burstSpin,
    });
    burstSpin = -burstSpin;
    pendingPaint = true;
    sync();
  }, pointerOptions);
  window.addEventListener("pointercancel", (event) => {
    if (event.pointerType === "mouse") resetHover();
    else if (press?.id === event.pointerId) resetPointer();
  }, pointerOptions);
  window.addEventListener("pointerout", (event) => {
    if (event.pointerType === "mouse" && !event.relatedTarget) resetHover();
  }, pointerOptions);
  window.addEventListener("scroll", resetHover, pointerOptions);
  window.addEventListener("blur", resetHover);
  mouse.addEventListener("change", () => {
    resetHover();
  });

  document.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || event.key.toLowerCase() !== "k" || event.repeat || event.isComposing
      || event.keyCode === 229 || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey
      || !activePage || document.hidden || transitionStart !== null || togglePending) return;
    const target = event.composedPath()[0];
    if (target instanceof Element && (target.isContentEditable || target.closest("input, textarea, select"))) return;
    if (motion.matches && (openingPending || elapsed - openingStart < loginOpeningDuration)) {
      // Let the tree appear before scattering even when the shortcut is pressed on arrival.
      togglePending = true;
    } else {
      startMorph();
      sync();
    }
  });

  motion.addEventListener("change", () => {
    if (!motion.matches) {
      openingPending = false;
      if (togglePending) startMorph();
      openingStart = elapsed - loginOpeningDuration;
      transitionStart = null;
      page.classList.remove("is-login-entering");
    }
    pendingPaint = true;
    sync();
  });
  document.addEventListener("visibilitychange", sync);
  window.addEventListener("pagehide", () => {
    activePage = false;
    sync();
  });
  window.addEventListener("pageshow", (event) => {
    activePage = true;
    if (event.persisted && !cube && transitionStart === null) openingPending = motion.matches;
    sync();
  });

  if ("IntersectionObserver" in window) {
    const sectionObserver = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting && entry.intersectionRatio > 0;
      sync();
    }, { threshold: .01 });
    sectionObserver.observe(stage);
  } else {
    visible = true;
  }
  if ("ResizeObserver" in window) {
    const sizeObserver = new ResizeObserver(resize);
    sizeObserver.observe(stage);
    sizeObserver.observe(art);
  }
  window.addEventListener("resize", () => {
    hideCursorGlow();
    resize();
  }, { passive: true });
  resize();
}
