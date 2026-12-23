import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {
  createZoomSignature,
  MAX_OPACITY,
  OFFSET_POSITION,
  STAR_DENSITY,
  ZOOM_THRESHOLD,
  revealProgress,
  sampleSignaturePixels,
  zoomOutProgress,
  zoomProgress,
} from '../js/zoomSignature.js';

function fakeCanvasFactory() {
  return () => ({
    width: 0,
    height: 0,
    getContext: () => ({
      clearRect() {},
      fillText() {},
      measureText() { return { width: 700 }; },
      getImageData(_x, _y, width, height) {
        const data = new Uint8ClampedArray(width * height * 4);
        for (let y = STAR_DENSITY * 4; y < height - 20; y += STAR_DENSITY * 2) {
          const x = Math.floor(width * .5 / STAR_DENSITY) * STAR_DENSITY;
          data[(y * width + x) * 4 + 3] = 255;
        }
        return { data };
      },
    }),
  });
}

test('afastamento normalizado e limiar ativam somente nos últimos 15%', () => {
  assert.equal(zoomProgress(110, 4.2, 110), 0);
  assert.equal(zoomProgress(4.2, 4.2, 110), 1);
  assert.equal(zoomOutProgress(4.2, 4.2, 110), 0);
  assert.equal(zoomOutProgress(110, 4.2, 110), 1);
  assert.equal(revealProgress(ZOOM_THRESHOLD - .001), 0);
  assert.equal(revealProgress(ZOOM_THRESHOLD), 0);
  assert.ok(revealProgress(.925) > 0 && revealProgress(.925) < 1);
  assert.equal(revealProgress(1), 1);
});

test('canvas off-screen amostra coordenadas da frase com densidade configurável', () => {
  const points = sampleSignaturePixels(fakeCanvasFactory());
  assert.ok(points.length > 0);
  assert.ok(points.every(({ x, y }) => x >= 0 && x <= 1 && y >= 0 && y <= 1));
  assert.equal(typeof OFFSET_POSITION.x, 'number');
});

test('assinatura inicia invisível, revela ao afastar e desfaz ao aproximar', () => {
  const camera = new THREE.PerspectiveCamera(42, 16 / 9, .05, 160);
  const signature = createZoomSignature({ camera, canvasFactory: fakeCanvasFactory() });
  assert.equal(signature.text, 'by: Bruno Soares');
  assert.equal(signature.points.visible, false);
  const normal = signature.update({ distance: 4.2, minDistance: 4.2, maxDistance: 110, time: 0 });
  assert.equal(normal.reveal, 0);
  assert.equal(signature.points.material.opacity, 0);
  const partial = signature.update({ distance: 102, minDistance: 4.2, maxDistance: 110, time: 1000 });
  assert.ok(partial.reveal > 0 && partial.reveal < 1);
  assert.ok(signature.points.material.opacity > 0);
  const full = signature.update({ distance: 110, minDistance: 4.2, maxDistance: 110, time: 2000 });
  assert.equal(full.reveal, 1);
  assert.equal(signature.points.material.opacity, MAX_OPACITY);
  assert.ok(signature.points.geometry.getAttribute('position').count > 0);
  const retreat = signature.update({ distance: 4.2, minDistance: 4.2, maxDistance: 110, time: 3000 });
  assert.equal(retreat.reveal, 0);
  assert.equal(signature.points.visible, false);
  signature.dispose();
  assert.equal(camera.children.length, 0);
});
