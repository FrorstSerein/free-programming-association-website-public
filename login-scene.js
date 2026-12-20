import {
  loginRootY,
  loginLens,
  loginWaterHeight,
  loginReflectedWaterY,
  paintLoginWater,
  loginPointerInfluence,
  projectLoginCubePoint,
  paintLoginCube
} from "./login-water.js";
import {
  loginBurstCount,
  loginVoidDelay,
  loginVoidRelease,
  paintLoginGlow,
  updateLoginBursts,
  scatterLoginPoint,
  scatterLoginStar,
  advanceLoginVoid,
  bendLoginPoint,
  bendLoginScenePoint,
  trailLoginPoint,
  paintLoginRipples,
  paintLoginVoid
} from "./login-effects.js";
import { createLoginGeometry, loginCircle, loginCubeY, loginCubeSide, loginMix, loginUnit, loginEase } from "./login-geometry.js";

const loginSceneWidth = 680;
const loginSceneHeight = 544;
const loginRootX = 340;
const loginOpeningDuration = 1.65;
const loginScatterDuration = .84;
const loginMorphDuration = 3.15;
const loginCodeHoverDuration = .2;
const loginTapSlopSquared = 8 ** 2;
const loginCodeMarks = [
  ["{}", 606, 63, 28, .70, true],
  ["while()", 82, 92, 15, .53, true],
  ["for", 626, 237, 15, .47, true],
  ["</>", 37, 253, 17, .35, false],
  ["#include", 105, 380, 13, .28, false],
  ["0x01", 617, 369, 14, .32, false],
  ["[]", 272, 31, 14, .27, false],
];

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

function paintTreeLights(context, box, camera, time, points, glint, age) {
  context.save();
  context.setTransform(box.scale * box.ratioX, 0, 0, box.scale * box.ratioY,
    box.left * box.ratioX, box.top * box.ratioY);
  for (const point of points) {
    const depth = point.treeZ * camera.treeCos - point.treeX * camera.treeSin;
    const perspective = loginLens / (loginLens - depth);
    const progress = loginEase(loginUnit((age - point.delay) / .82));
    const targetX = (point.treeX * camera.treeCos + point.treeZ * camera.treeSin) * perspective;
    const x = camera.centerX + loginMix(point.scatterX, targetX, progress);
    const y = loginRootY + camera.offsetY - loginMix(point.scatterY, point.treeY * perspective, progress);
    const radius = 2.1 + Math.cos(time * 1.8 + point.treeX) * .9;
    paintLoginGlow(context, glint, x, y, radius * 7, radius * 7, .88);
    context.fillStyle = "#fff5bd";
    context.globalAlpha = .9;
    context.beginPath();
    context.arc(x, y, radius, 0, loginCircle);
    context.fill();
  }
  context.restore();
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
  let decorations;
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
    if (decorations && !cubeShape && opening >= 1 && scatter < .04 && !hole && !interaction.bursts.length) {
      paintTreeLights(context, box, camera, time, decorations.points, decorations.glow,
        fixed ? 2 : elapsed - (decorations.started ??= elapsed));
    }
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

  document.addEventListener("club:lights", () => {
    decorations = decorations ? null : {
      glow: createLoginGlow(["#fffbbe", "#ffc45899", "#ff773400"]),
      points: geometry.groups.flatMap(group => group.points.filter((p, i) => i % 193 === 0 && p.treeY > 153)),
    };
    pendingPaint = true;
    sync();
  });
  function startMorph() {
    cube = !cube;
    document.dispatchEvent(new CustomEvent("club:cube", { detail: cube }));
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
      startedAt: performance.now() / 1000, canHold: event.pointerType === "touch" || mouse.matches, held: false,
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

  function changeShape() {
    if (!activePage || document.hidden || transitionStart !== null || togglePending) return;
    if (motion.matches && (openingPending || elapsed - openingStart < loginOpeningDuration)) {
      // Let the tree appear before scattering even when the shortcut is pressed on arrival.
      togglePending = true;
    } else {
      startMorph();
      sync();
    }
  }
  document.addEventListener("club:shape", changeShape);
  document.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || event.key.toLowerCase() !== "k" || event.repeat || event.isComposing
      || event.keyCode === 229 || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const target = event.composedPath()[0];
    if (target instanceof Element && (target.isContentEditable || target.closest("input, textarea, select"))) return;
    changeShape();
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
