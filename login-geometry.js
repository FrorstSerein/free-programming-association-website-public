const loginCubeY = 221;
const loginCubeSide = 123;
const loginDensity = 1.5;
const loginCircle = 2 * Math.PI;

function loginUnit(value) {
  return Math.min(1, Math.max(0, value));
}

export function loginEase(fraction) {
  return fraction * fraction * (3 - 2 * fraction);
}

function loginMix(start, end, fraction) {
  return start + (end - start) * fraction;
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

export { createLoginGeometry, loginCircle, loginCubeY, loginCubeSide, loginMix, loginUnit };
