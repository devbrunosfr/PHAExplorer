export const ORBIT_SCALE = 5.7;
export const SIMULATION_DAYS_PER_SECOND = 5;
export const UNIX_JD = 2440587.5;
const DEG = Math.PI / 180;
const TWO_PI = 2 * Math.PI;

export function dateToJulian(date) {
  return new Date(date).getTime() / 86400000 + UNIX_JD;
}

export function visualOrbit(raw) {
  return {
    a: raw.a ?? raw.semiMajorAxisAU,
    e: raw.e ?? raw.eccentricity,
    i: raw.i ?? raw.inclinationDeg ?? 0,
    om: raw.om ?? raw.nodeDeg ?? 0,
    w: raw.w ?? 0,
    ma: raw.ma ?? raw.phaseDeg ?? 0,
    per: raw.per ?? null,
  };
}

export function solveKepler(meanAnomalyRad, eccentricity) {
  const M = ((meanAnomalyRad + Math.PI) % TWO_PI + TWO_PI) % TWO_PI - Math.PI;
  let E = eccentricity < .8 ? M : (M < 0 ? -Math.PI : Math.PI);
  for (let iteration = 0; iteration < 30; iteration += 1) {
    const step = (E - eccentricity * Math.sin(E) - M) / (1 - eccentricity * Math.cos(E));
    E -= step;
    if (Math.abs(step) < 1e-11) break;
  }
  return E;
}

export function trueAnomalyAt(orbit, epochJD, simulationJD) {
  const M = orbit.ma * DEG + TWO_PI * (simulationJD - epochJD) / orbit.per;
  const E = solveKepler(M, orbit.e);
  return Math.atan2(Math.sqrt(1 - orbit.e ** 2) * Math.sin(E), Math.cos(E) - orbit.e);
}

// Eclíptica J2000 mapeada para Three.js: eixo Y é normal; (x,y,z)_astro -> (x,z,-y)_3D.
export function positionAtTrueAnomaly(raw, anomaly, scale = ORBIT_SCALE, target = {}) {
  const a = raw.a ?? raw.semiMajorAxisAU;
  const e = raw.e ?? raw.eccentricity;
  const inclination = (raw.i ?? raw.inclinationDeg ?? 0) * DEG;
  const node = (raw.om ?? raw.nodeDeg ?? 0) * DEG;
  const argument = (raw.w ?? 0) * DEG + anomaly;
  const radius = a * scale * (1 - e * e) / (1 + e * Math.cos(anomaly));
  const cosNode = Math.cos(node), sinNode = Math.sin(node);
  const cosArg = Math.cos(argument), sinArg = Math.sin(argument), cosI = Math.cos(inclination);
  target.x = radius * (cosNode * cosArg - sinNode * sinArg * cosI);
  target.y = radius * sinArg * Math.sin(inclination);
  target.z = -radius * (sinNode * cosArg + cosNode * sinArg * cosI);
  return target;
}

export function propagatedPosition(orbit, epochJD, simulationJD, scale = ORBIT_SCALE, target = {}) {
  return positionAtTrueAnomaly(orbit, trueAnomalyAt(orbit, epochJD, simulationJD), scale, target);
}
