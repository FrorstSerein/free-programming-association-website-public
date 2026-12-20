import { loginCircle, loginCubeY, loginEase, loginMix, loginUnit } from "./login-geometry.js";
import { bendLoginScenePoint } from "./login-effects.js";

export const loginRootY = 441;
const loginWaterEye = 119;
export const loginLens = 710;

export function loginWaterHeight(x, z, radius, time) {
  const swell = Math.sin(radius * .137 - time * 4.7);
  const cross = Math.sin(x * .038 + z * .044 + time * 2.12);
  const chop = Math.sin(x * .023 - z * .056 - time * 1.67);
  return (22 * swell * (.74 + .26 * swell * swell) + 10 * cross + 4.5 * chop) / (1 + radius * .0105);
}

export function loginReflectedWaterY(x, depth, centerX, horizon, time) {
  const perspective = 1 + depth / loginWaterEye;
  const worldX = (x - centerX) / perspective;
  const z = loginLens * (1 - 1 / perspective);
  const height = loginWaterHeight(worldX, z, Math.hypot(worldX, z), time);
  return horizon + depth - height * perspective * .73;
}

export function paintLoginWater(context, geometry, time, strength, compact, centerX, box, hole) {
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

export function loginPointerInfluence(dx, dy, strength, cubeMix) {
  const radius = 93;
  const influence = Math.max(0, 1 - (dx * dx + dy * dy) / (radius * radius));
  return influence * influence * strength * (.52 - .28 * cubeMix);
}

export function projectLoginCubePoint(x, y, z, camera, projection) {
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

export function paintLoginCube(context, geometry, camera, light, time, strength, box, hole) {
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
