import * as THREE from 'three';

const asteroidGeometry = new THREE.IcosahedronGeometry(1, 1);
asteroidGeometry.userData.shared = true;
const asteroidMaterial = new THREE.MeshStandardMaterial({ color: 0xb99a78, roughness: .96, metalness: .03, flatShading: true });
asteroidMaterial.userData.shared = true;
let markerTexture;

function canvasTexture(width, height, painter) {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  painter(canvas.getContext('2d'), width, height);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 2;
  return texture;
}

function createSunTexture() {
  return canvasTexture(512, 256, (ctx, width, height) => {
    const gradient = ctx.createRadialGradient(width * .46, height * .42, 8, width * .46, height * .42, width * .62);
    gradient.addColorStop(0, '#fff8c9');
    gradient.addColorStop(.18, '#ffd46b');
    gradient.addColorStop(.58, '#ff8d3f');
    gradient.addColorStop(1, '#d84e2d');
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, width, height);
    for (let i = 0; i < 130; i += 1) {
      const x = Math.random() * width;
      const y = Math.random() * height;
      const r = Math.random() * 8 + 1;
      ctx.fillStyle = `rgba(255, ${150 + Math.floor(Math.random() * 80)}, ${70 + Math.floor(Math.random() * 90)}, ${Math.random() * .22})`;
      ctx.beginPath();
      ctx.ellipse(x, y, r * 2.4, r * .55, Math.random(), 0, Math.PI * 2);
      ctx.fill();
    }
  });
}

function createEarthTexture() {
  return canvasTexture(768, 384, (ctx, width, height) => {
    const ocean = ctx.createLinearGradient(0, 0, 0, height);
    ocean.addColorStop(0, '#163a6b');
    ocean.addColorStop(.5, '#0a5b84');
    ocean.addColorStop(1, '#071b45');
    ctx.fillStyle = ocean;
    ctx.fillRect(0, 0, width, height);

    const continents = [
      [[.22,.2],[.29,.13],[.38,.18],[.42,.28],[.36,.36],[.31,.48],[.24,.42],[.18,.31]],
      [[.49,.16],[.57,.2],[.61,.29],[.57,.39],[.49,.34],[.47,.25]],
      [[.68,.18],[.8,.2],[.87,.32],[.81,.4],[.72,.38],[.66,.29]],
      [[.64,.51],[.73,.53],[.78,.66],[.72,.79],[.64,.7],[.6,.58]],
      [[.4,.52],[.46,.57],[.44,.7],[.37,.84],[.32,.68]],
    ];
    continents.forEach((points, index) => {
      ctx.beginPath();
      points.forEach(([x, y], pointIndex) => {
        const px = x * width;
        const py = y * height;
        if (pointIndex === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      });
      ctx.closePath();
      const land = ctx.createLinearGradient(0, height * .1, 0, height * .9);
      land.addColorStop(0, index % 2 ? '#94ad72' : '#c5b26d');
      land.addColorStop(1, '#526c4d');
      ctx.fillStyle = land;
      ctx.fill();
      ctx.globalAlpha = .45;
      ctx.fillStyle = '#d8c48a';
      ctx.fill();
      ctx.globalAlpha = 1;
    });

    ctx.globalAlpha = .23;
    for (let i = 0; i < 18; i += 1) {
      ctx.fillStyle = '#f7fbff';
      ctx.beginPath();
      ctx.ellipse(Math.random() * width, 35 + Math.random() * height * .75, 20 + Math.random() * 60, 3 + Math.random() * 8, Math.random(), 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
  });
}

function createGlowTexture() {
  return canvasTexture(256, 256, (ctx, width, height) => {
    const gradient = ctx.createRadialGradient(width / 2, height / 2, 0, width / 2, height / 2, width / 2);
    gradient.addColorStop(0, 'rgba(255, 215, 123, .85)');
    gradient.addColorStop(.2, 'rgba(255, 145, 67, .42)');
    gradient.addColorStop(.62, 'rgba(255, 103, 48, .12)');
    gradient.addColorStop(1, 'rgba(255, 103, 48, 0)');
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, width, height);
  });
}

function createMarkerTexture() {
  return canvasTexture(128, 128, (ctx, width, height) => {
    ctx.strokeStyle = 'rgba(108, 219, 255, .9)';
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.arc(width / 2, height / 2, 38, 0, Math.PI * 2);
    ctx.stroke();
    ctx.strokeStyle = 'rgba(108, 219, 255, .26)';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(width / 2, height / 2, 50, 0, Math.PI * 2);
    ctx.stroke();
  });
}

function createSelectionHalo(color = 0x6cdbff) {
  const halo = new THREE.Mesh(
    new THREE.TorusGeometry(1, .012, 8, 64),
    new THREE.MeshBasicMaterial({ color, transparent: true, opacity: .9 })
  );
  halo.rotation.x = Math.PI / 2;
  halo.visible = false;
  halo.userData.isSelectionHalo = true;
  return halo;
}

export function createSun() {
  const group = new THREE.Group();
  group.name = 'sun';
  group.userData = { type: 'sun', selectable: true };
  const radius = 1.12;
  const sphere = new THREE.Mesh(
    new THREE.SphereGeometry(radius, 48, 32),
    new THREE.MeshBasicMaterial({ map: createSunTexture(), color: 0xffffff })
  );
  sphere.userData.selectableRoot = group;
  group.add(sphere);
  const glow = new THREE.Sprite(new THREE.SpriteMaterial({ map: createGlowTexture(), color: 0xffa34d, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false }));
  glow.scale.set(4.7, 4.7, 1);
  group.add(glow);
  const halo = createSelectionHalo(0xffc066);
  halo.scale.setScalar(1.25);
  group.add(halo);
  group.userData.radius = radius;
  group.userData.label = 'SOL';
  group.userData.info = {
    id: 'sun', type: 'sun', name: 'Sol', classLabel: 'ESTRELA · G2V', color: '#ffb75d',
    description: 'A estrela central do sistema. A superfície visível em imagens comuns é a fotosfera — a coroa é uma camada atmosférica externa, não uma superfície.',
    details: [
      ['TIPO', 'Estrela da sequência principal', 'classe espectral G2V'],
      ['FOTOSFERA', '≈ 5.778 K', 'temperatura efetiva aproximada'],
      ['DIÂMETRO', '≈ 1,39 milhão km', 'valor médio aproximado'],
      ['SOL → TERRA', '≈ 1 UA', '≈ 149,6 milhões km em média'],
    ],
  };
  return group;
}

export function createEarth() {
  const group = new THREE.Group();
  group.name = 'earth';
  group.userData = { type: 'earth', selectable: true };
  const radius = .38;
  const earth = new THREE.Mesh(
    new THREE.SphereGeometry(radius, 48, 32),
    new THREE.MeshStandardMaterial({ map: createEarthTexture(), roughness: .92, metalness: .02 })
  );
  earth.rotation.z = THREE.MathUtils.degToRad(-23.4);
  earth.userData.selectableRoot = group;
  group.add(earth);
  const atmosphere = new THREE.Mesh(
    new THREE.SphereGeometry(radius * 1.08, 40, 24),
    new THREE.MeshBasicMaterial({ color: 0x55c9ff, transparent: true, opacity: .16, side: THREE.BackSide, blending: THREE.AdditiveBlending, depthWrite: false })
  );
  group.add(atmosphere);
  const halo = createSelectionHalo(0x6cdbff);
  halo.scale.setScalar(1.15);
  group.add(halo);
  group.userData.radius = radius;
  group.userData.label = 'TERRA';
  group.userData.info = {
    id: 'earth', type: 'earth', name: 'Terra', classLabel: 'PLANETA · CORPO PRINCIPAL', color: '#6cdbff',
    description: 'O terceiro planeta do Sistema Solar. Nesta cena didática, sua escala foi ampliada para permanecer reconhecível ao lado das trajetórias orbitais.',
    details: [
      ['DIÂMETRO MÉDIO', '≈ 12.742 km', 'valor médio aproximado'],
      ['ROTAÇÃO SIDERAL', '≈ 23 h 56 min', 'período em relação às estrelas'],
      ['PERÍODO ORBITAL', '≈ 365,25 dias', 'uma revolução ao redor do Sol'],
      ['DISTÂNCIA DO SOL', '≈ 1 UA', '≈ 149,6 milhões km em média'],
    ],
  };
  return group;
}

export function createAsteroid(neo) {
  const group = new THREE.Group();
  group.name = neo.id;
  group.userData = { type: 'neo', selectable: true, neo, label: neo.name };
  const size = neo.visual?.size ?? neo.size ?? .12;
  const asteroid = new THREE.Mesh(asteroidGeometry, asteroidMaterial);
  asteroid.scale.setScalar(size);
  asteroid.rotation.set(.4, .7, .1);
  asteroid.userData.selectableRoot = group;
  group.add(asteroid);
  const halo = createSelectionHalo(0xffb75d);
  halo.scale.setScalar(size * 2.1);
  halo.rotation.x = Math.PI / 2;
  group.add(halo);
  group.userData.radius = size;
  group.userData.label = neo.name.replace('NEO · ', '');
  const real = neo.dataType === 'real';
  const available = (value, suffix = '') => value === null || value === undefined ? 'não disponível' : `${value}${suffix}`;
  const orbitDetails = real ? [
    ['e · EXCENTRICIDADE', neo.orbit.e.toFixed(6), 'adimensional'],
    ['a · SEMIEIXO MAIOR', neo.orbit.a.toFixed(6) + ' UA', 'não é distância atual'],
    ['i · INCLINAÇÃO', neo.orbit.i.toFixed(4) + '°', 'graus'],
    ['Ω · NODO ASCENDENTE', neo.orbit.om.toFixed(4) + '°', 'graus'],
    ['ω · ARG. PERIÉLIO', neo.orbit.w.toFixed(4) + '°', 'graus'],
    ['M · ANOMALIA MÉDIA', neo.orbit.ma.toFixed(4) + '°', 'na época dos elementos'],
    ['q · PERIÉLIO', neo.orbit.q.toFixed(6) + ' UA', 'distância heliocêntrica no periélio'],
    ['P · PERÍODO', neo.orbit.per.toFixed(3) + ' dias', 'elemento orbital NASA/JPL'],
    ['MOID · AUDITORIA', available(neo.moidAU, ' UA'), 'mínimo entre órbitas; não é aproximação atual; fora do ML'],
    ['H · AUDITORIA', available(neo.absoluteMagnitudeH), 'magnitude absoluta; fora do ML'],
  ] : [
    ['a · ÓRBITA VISUAL', neo.orbit.semiMajorAxisAU.toFixed(2) + ' UA', 'parâmetro demonstrativo'],
    ['e · ÓRBITA VISUAL', neo.orbit.eccentricity.toFixed(2), 'parâmetro demonstrativo'],
  ];
  group.userData.info = {
    id: neo.id, type: 'neo', name: neo.name, classLabel: real ? 'PHA OFICIAL · NASA/JPL' : 'NEO · DEMONSTRATIVO', color: '#ffb75d',
    description: real ? 'Asteroide próximo da Terra classificado como PHA pela NASA/JPL. Identidade e elementos reais; forma, rotação e tamanho visual artísticos. PHA não significa colisão prevista.' : neo.description,
    details: [
      ['NATUREZA DO DADO', real ? 'Real · snapshot NASA/JPL' : 'Simulado', 'aparência visual ilustrativa'],
      ['PHA OFICIAL NASA/JPL', real ? 'Sim · fonte oficial' : 'não disponível', 'distinto da predição ML'],
      ['DIÂMETRO', available(neo.diameterKm, ' km'), 'campo físico publicado quando disponível'],
      ['VELOCIDADE', available(neo.velocityKmS, ' km/s'), 'não inferida a partir da animação'],
      ['DISTÂNCIA ATUAL', 'não disponível', 'não confundir com aproximação mínima'],
      ['APROXIMAÇÃO MÍNIMA', 'não disponível', 'não é MOID nem distância atual'],
      ...orbitDetails,
    ],
  };
  return group;
}

export function createMarker() {
  markerTexture ||= createMarkerTexture();
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: markerTexture, transparent: true, opacity: .6, depthWrite: false, blending: THREE.AdditiveBlending }));
  sprite.scale.set(.44, .44, 1);
  return sprite;
}

export function disposeBody(root) {
  root.traverse((child) => {
    if (!child.isMesh && !child.isSprite) return;
    if (!child.geometry?.userData.shared) child.geometry?.dispose();
    if (Array.isArray(child.material)) child.material.forEach((material) => material.dispose());
    else if (!child.material?.userData.shared) child.material?.dispose();
    child.material?.map?.dispose();
  });
}
