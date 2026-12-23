import * as THREE from 'three';

// Ajustes públicos do Easter Egg. O zoom é normalizado entre minDistance e maxDistance.
export const ZOOM_THRESHOLD = 0.85;
export const STAR_DENSITY = 7;
export const MAX_OPACITY = 0.55;
export const OFFSET_POSITION = Object.freeze({ x: 0, y: 0 });

const SIGNATURE_TEXT = 'by: Bruno Soares';
const CANVAS_WIDTH = 1200;
const CANVAS_HEIGHT = 250;
const ANCHOR_DEPTH = 8;
const TOP_NDC = 0.34;
const TEXT_ASPECT_RATIO = CANVAS_WIDTH / CANVAS_HEIGHT;
const MAX_TEXT_WIDTH_RATIO = 0.42;
const DESKTOP_MAX_TEXT_HEIGHT_RATIO = 0.12;
const MOBILE_MAX_TEXT_HEIGHT_RATIO = 0.15;
const STAR_SIZE_PX = 1.55;
const BASE_COLOR = new THREE.Color(0x9ed8ff);

function clamp(value, min = 0, max = 1) {
  return Math.min(Math.max(value, min), max);
}

export function zoomProgress(distance, minDistance, maxDistance) {
  if (!Number.isFinite(distance) || !Number.isFinite(minDistance) || !Number.isFinite(maxDistance)) return 0;
  if (maxDistance <= minDistance) return 0;
  return clamp((maxDistance - distance) / (maxDistance - minDistance));
}

export function zoomOutProgress(distance, minDistance, maxDistance) {
  return 1 - zoomProgress(distance, minDistance, maxDistance);
}

export function revealProgress(normalizedZoomOut) {
  return clamp((normalizedZoomOut - ZOOM_THRESHOLD) / (1 - ZOOM_THRESHOLD));
}

function smoothstep(value) {
  const t = clamp(value);
  return t * t * (3 - 2 * t);
}

function seededRandom(seed) {
  let value = seed >>> 0;
  return () => {
    value = (value * 1664525 + 1013904223) >>> 0;
    return value / 4294967296;
  };
}

function createTextCanvas(canvasFactory) {
  const canvas = canvasFactory?.() || document.createElement('canvas');
  canvas.width = CANVAS_WIDTH;
  canvas.height = CANVAS_HEIGHT;
  const context = canvas.getContext('2d', { willReadFrequently: true });
  if (!context) throw new Error('Canvas 2D indisponível para a assinatura estelar.');
  context.clearRect(0, 0, CANVAS_WIDTH, CANVAS_HEIGHT);
  context.fillStyle = '#ffffff';
  const fontFamily = '"Avenir Next", "Montserrat", "Century Gothic", Arial, sans-serif';
  let fontSize = 122;
  context.font = `600 ${fontSize}px ${fontFamily}`;
  const measuredWidth = typeof context.measureText === 'function'
    ? context.measureText(SIGNATURE_TEXT).width
    : CANVAS_WIDTH * .88;
  if (measuredWidth > CANVAS_WIDTH * .92) {
    fontSize *= (CANVAS_WIDTH * .92) / measuredWidth;
    context.font = `600 ${fontSize}px ${fontFamily}`;
  }
  context.textAlign = 'center';
  context.textBaseline = 'middle';
  context.fillText(SIGNATURE_TEXT, CANVAS_WIDTH / 2, CANVAS_HEIGHT / 2 + 2);
  return { canvas, context };
}

export function sampleSignaturePixels(canvasFactory) {
  const { canvas, context } = createTextCanvas(canvasFactory);
  const pixels = context.getImageData(0, 0, canvas.width, canvas.height).data;
  const points = [];
  for (let y = 0; y < canvas.height; y += STAR_DENSITY) {
    for (let x = 0; x < canvas.width; x += STAR_DENSITY) {
      if (pixels[(y * canvas.width + x) * 4 + 3] > 128) {
        points.push({ x: x / canvas.width, y: y / canvas.height });
      }
    }
  }
  return points;
}

function viewportSizeAtDepth(camera, depth) {
  const height = 2 * Math.tan(THREE.MathUtils.degToRad(camera.fov) / 2) * depth;
  return { width: height * camera.aspect, height };
}

function textLayout(camera, viewport) {
  // A largura deriva da altura e da proporção do canvas original. Assim, o
  // texto nunca é esticado horizontalmente quando o viewport muda de formato.
  const isMobile = camera.aspect < 0.8;
  const maxHeight = viewport.height * (
    isMobile ? MOBILE_MAX_TEXT_HEIGHT_RATIO : DESKTOP_MAX_TEXT_HEIGHT_RATIO
  );
  const maxWidth = viewport.width * MAX_TEXT_WIDTH_RATIO;
  const height = Math.min(maxHeight, maxWidth / TEXT_ASPECT_RATIO);
  return {
    width: height * TEXT_ASPECT_RATIO,
    height,
  };
}

function targetPosition(point, viewport, camera) {
  const layout = textLayout(camera, viewport);
  const top = viewport.height * TOP_NDC;
  const width = layout.width;
  const height = layout.height;
  return new THREE.Vector3(
    -width / 2 + point.x * width + OFFSET_POSITION.x,
    top - point.y * height + OFFSET_POSITION.y,
    -ANCHOR_DEPTH,
  );
}

/**
 * Creates a camera-attached, depth-free particle layer. It is intentionally independent
 * from the orbital starfield so it cannot affect raycasting, labels, or simulation state.
 */
export function createZoomSignature({ camera, canvasFactory } = {}) {
  if (!camera) throw new Error('A câmera é obrigatória para a assinatura estelar.');
  const textPoints = sampleSignaturePixels(canvasFactory);
  const random = seededRandom(0x42534f); // stable placement keeps the normal state organic, not flashing.
  const count = textPoints.length;
  const positions = new Float32Array(count * 3);
  const colors = new Float32Array(count * 3);
  const startPositions = [];
  const targetPositions = [];
  const phases = new Float32Array(count);
  const initialViewport = viewportSizeAtDepth(camera, ANCHOR_DEPTH);

  for (let index = 0; index < count; index += 1) {
    const start = new THREE.Vector3(
      (random() - .5) * initialViewport.width * 1.1,
      (random() - .5) * initialViewport.height * 1.15,
      -ANCHOR_DEPTH + (random() - .5) * 1.2,
    );
    startPositions.push(start);
      targetPositions.push(targetPosition(textPoints[index], initialViewport, camera));
    phases[index] = random() * Math.PI * 2;
    positions[index * 3] = start.x;
    positions[index * 3 + 1] = start.y;
    positions[index * 3 + 2] = start.z;
    colors[index * 3] = BASE_COLOR.r;
    colors[index * 3 + 1] = BASE_COLOR.g;
    colors[index * 3 + 2] = BASE_COLOR.b;
  }

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  const material = new THREE.PointsMaterial({
    size: STAR_SIZE_PX,
    sizeAttenuation: false,
    vertexColors: true,
    transparent: true,
    opacity: 0,
    depthTest: false,
    depthWrite: false,
  });
  const points = new THREE.Points(geometry, material);
  points.name = 'zoom-signature-stars';
  points.visible = false;
  points.frustumCulled = false;
  points.renderOrder = 20;
  camera.add(points);

  function updateTargets() {
    const viewport = viewportSizeAtDepth(camera, ANCHOR_DEPTH);
    for (let index = 0; index < count; index += 1) {
      targetPositions[index].copy(targetPosition(textPoints[index], viewport, camera));
    }
  }

  function update({ distance, minDistance, maxDistance, time = 0 } = {}) {
    const progress = revealProgress(zoomOutProgress(distance, minDistance, maxDistance));
    const eased = smoothstep(progress);
    const positionAttribute = geometry.getAttribute('position');
    const colorAttribute = geometry.getAttribute('color');
    for (let index = 0; index < count; index += 1) {
      const start = startPositions[index];
      const target = targetPositions[index];
      const currentX = start.x + (target.x - start.x) * eased;
      const currentY = start.y + (target.y - start.y) * eased;
      const currentZ = start.z + (target.z - start.z) * eased;
      const twinkle = .86 + Math.sin(time * .0032 + phases[index]) * .14 * eased;
      const offset = index * 3;
      positionAttribute.array[offset] = currentX;
      positionAttribute.array[offset + 1] = currentY;
      positionAttribute.array[offset + 2] = currentZ;
      colorAttribute.array[offset] = BASE_COLOR.r * twinkle;
      colorAttribute.array[offset + 1] = BASE_COLOR.g * twinkle;
      colorAttribute.array[offset + 2] = BASE_COLOR.b * twinkle;
    }
    positionAttribute.needsUpdate = true;
    colorAttribute.needsUpdate = true;
    material.opacity = MAX_OPACITY * eased;
    points.visible = eased > 0;
    return { normalizedZoom: zoomProgress(distance, minDistance, maxDistance), normalizedZoomOut: zoomOutProgress(distance, minDistance, maxDistance), reveal: eased };
  }

  function dispose() {
    camera.remove(points);
    geometry.dispose();
    material.dispose();
  }

  return { points, update, updateTargets, dispose, count, text: SIGNATURE_TEXT };
}
