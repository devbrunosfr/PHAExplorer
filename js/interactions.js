import * as THREE from 'three';

export function createInteractionController({ canvas, camera, getPickables, onSelect, onFocus }) {
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  const down = new THREE.Vector2();
  let downAt = 0;

  function pointerPosition(event) {
    const rect = canvas.getBoundingClientRect();
    pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
    pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
  }

  function pick(event) {
    pointerPosition(event);
    raycaster.setFromCamera(pointer, camera);
    const intersections = raycaster.intersectObjects(getPickables(), true);
    const hit = intersections.find((item) => item.object.userData.selectableRoot)?.object;
    const root = hit?.userData.selectableRoot;
    if (root) onSelect(root);
  }

  canvas.addEventListener('pointerdown', (event) => {
    down.set(event.clientX, event.clientY);
    downAt = performance.now();
  });
  canvas.addEventListener('pointerup', (event) => {
    const distance = Math.hypot(event.clientX - down.x, event.clientY - down.y);
    if (distance < 7 && performance.now() - downAt < 650) pick(event);
  });
  canvas.addEventListener('dblclick', (event) => {
    pointerPosition(event);
    raycaster.setFromCamera(pointer, camera);
    const intersections = raycaster.intersectObjects(getPickables(), true);
    const hit = intersections.find((item) => item.object.userData.selectableRoot)?.object;
    if (hit?.userData.selectableRoot) onFocus(hit.userData.selectableRoot);
  });
  canvas.addEventListener('pointermove', (event) => {
    pointerPosition(event);
    raycaster.setFromCamera(pointer, camera);
    const hasHit = raycaster.intersectObjects(getPickables(), true).some((item) => item.object.userData.selectableRoot);
    canvas.style.cursor = hasHit ? 'pointer' : '';
  });
}
