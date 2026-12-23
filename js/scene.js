import * as THREE from 'three';
import { positionAtTrueAnomaly } from './orbitalMechanics.js';

function createStarfield() {
  const count = 1300;
  const positions = new Float32Array(count * 3);
  const colors = new Float32Array(count * 3);
  const color = new THREE.Color();
  for (let i = 0; i < count; i += 1) {
    const radius = 20 + Math.random() * 38;
    const theta = Math.random() * Math.PI * 2;
    const phi = Math.acos((Math.random() * 2) - 1);
    const index = i * 3;
    positions[index] = radius * Math.sin(phi) * Math.cos(theta);
    positions[index + 1] = radius * Math.cos(phi);
    positions[index + 2] = radius * Math.sin(phi) * Math.sin(theta);
    const tint = Math.random();
    color.setRGB(.47 + tint * .33, .64 + tint * .27, .88 + tint * .12);
    colors[index] = color.r;
    colors[index + 1] = color.g;
    colors[index + 2] = color.b;
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  const material = new THREE.PointsMaterial({ size: .055, vertexColors: true, transparent: true, opacity: .75, sizeAttenuation: true, depthWrite: false });
  return new THREE.Points(geometry, material);
}

export function orbitalPosition(orbit, angle, scale = 5.7) {
  return positionAtTrueAnomaly(orbit, angle, scale, new THREE.Vector3());
}

export function createOrbitLine(orbit, color = 0x3b9bc5, scale = 5.7) {
  const points = [];
  const segments = 160;
  for (let i = 0; i <= segments; i += 1) points.push(orbitalPosition(orbit, (i / segments) * Math.PI * 2, scale));
  const geometry = new THREE.BufferGeometry().setFromPoints(points);
  const material = new THREE.LineBasicMaterial({ color, transparent: true, opacity: .26, depthWrite: false });
  return new THREE.LineLoop(geometry, material);
}

export function createExplorerScene(container) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x040914);
  scene.fog = new THREE.FogExp2(0x040914, .008);

  const canvas = document.createElement('canvas');
  canvas.setAttribute('aria-label', 'Visualização 3D interativa do Sol, da Terra e de objetos próximos da órbita terrestre. Use as teclas 1 a 7 para selecionar corpos e F para focar o objeto selecionado.');
  canvas.setAttribute('role', 'application');
  canvas.setAttribute('tabindex', '0');
  canvas.setAttribute('aria-keyshortcuts', '1 2 3 4 5 6 7 F');
  container.appendChild(canvas);
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, powerPreference: 'high-performance' });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, window.matchMedia('(max-width: 780px)').matches ? 1.35 : 1.75));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.08;
  } catch (error) {
    console.error('[PHA & Explorer] Falha ao iniciar WebGLRenderer:', error);
    canvas.remove();
    return { error, scene, renderer: null };
  }

  const ambientLight = new THREE.AmbientLight(0x8ca5c7, 1.05);
  const sunLight = new THREE.PointLight(0xffd39b, 7.4, 120, 1.2);
  sunLight.position.set(0, 0, 0);
  const rimLight = new THREE.DirectionalLight(0x5b8bff, .18);
  rimLight.position.set(-5, 8, 6);
  scene.add(ambientLight, sunLight, rimLight, createStarfield());

  const celestialGroup = new THREE.Group();
  const orbitsGroup = new THREE.Group();
  const markersGroup = new THREE.Group();
  celestialGroup.name = 'celestial-bodies';
  orbitsGroup.name = 'orbits';
  markersGroup.name = 'markers';
  scene.add(celestialGroup, orbitsGroup, markersGroup);

  return { scene, renderer, canvas, celestialGroup, orbitsGroup, markersGroup };
}

export function resizeRenderer(renderer, camera, container) {
  const width = Math.max(container.clientWidth, 1);
  const height = Math.max(container.clientHeight, 1);
  renderer.setSize(width, height, false);
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
}

export function disposeScene(scene) {
  const geometries = new Set();
  const materials = new Set();
  const textures = new Set();
  scene.traverse((object) => {
    if (object.geometry && !geometries.has(object.geometry)) {
      geometries.add(object.geometry);
      object.geometry.dispose();
    }
    const objectMaterials = Array.isArray(object.material) ? object.material : [object.material];
    for (const material of objectMaterials) {
      if (!material) continue;
      if (materials.has(material)) continue;
      materials.add(material);
      for (const value of Object.values(material)) {
        if (value?.isTexture && !textures.has(value)) {
          textures.add(value);
          value.dispose();
        }
      }
      material.dispose();
    }
  });
}
