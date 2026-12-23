import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

export function createCamera(canvas) {
  const camera = new THREE.PerspectiveCamera(42, 1, .05, 160);
  camera.position.set(10.8, 7.4, 11.8);
  const controls = new OrbitControls(camera, canvas);
  // A câmera deve permanecer parada quando o usuário não está interagindo.
  // O amortecimento deixa uma rotação residual após soltar o mouse.
  controls.enableDamping = false;
  controls.autoRotate = false;
  controls.enablePan = false;
  controls.minDistance = 4.2;
  controls.maxDistance = 27;
  controls.rotateSpeed = .48;
  controls.zoomSpeed = .7;
  controls.minPolarAngle = .18;
  controls.maxPolarAngle = Math.PI - .18;
  controls.target.set(0, 0, 0);
  controls.saveState();
  return { camera, controls };
}

export function resetCamera(camera, controls) {
  controls.reset();
  camera.updateProjectionMatrix();
}

export function focusCameraOn(camera, controls, object) {
  if (!object) return;
  const target = new THREE.Vector3();
  object.getWorldPosition(target);
  const direction = new THREE.Vector3().subVectors(camera.position, controls.target).normalize();
  const distance = object.userData.type === 'sun' ? 6.2 : object.userData.type === 'earth' ? 3.4 : 4.4;
  controls.target.copy(target);
  camera.position.copy(target).add(direction.multiplyScalar(distance));
  controls.update();
}
