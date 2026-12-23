export const NEO_DATA = [
  {
    id: 'neo-demo-001', name: 'NEO · AZURE TRAIL', dataType: 'simulated', source: null,
    description: 'Objeto fictício para demonstrar uma órbita de baixa excentricidade próxima da região orbital terrestre.',
    orbit: { semiMajorAxisAU: 1.12, eccentricity: 0.18, inclinationDeg: 7, nodeDeg: 18, phaseDeg: 14, speed: 0.48 },
    diameterKm: null, velocityKmS: null, currentDistanceAU: null, approachDistanceAU: null, color: 0xb69573, size: 0.11,
  },
  {
    id: 'neo-demo-002', name: 'NEO · SABLE ARC', dataType: 'simulated', source: null,
    description: 'Trajetória visual demonstrativa com maior excentricidade; não representa uma efeméride publicada.',
    orbit: { semiMajorAxisAU: 1.35, eccentricity: 0.34, inclinationDeg: 12, nodeDeg: 132, phaseDeg: 78, speed: 0.34 },
    diameterKm: null, velocityKmS: null, currentDistanceAU: null, approachDistanceAU: null, color: 0xa78366, size: 0.14,
  },
  {
    id: 'neo-demo-003', name: 'NEO · POLARIS SWEEP', dataType: 'simulated', source: null,
    description: 'Exemplo de inclinação orbital mais acentuada para reforçar que as trajetórias não formam um cinturão plano.',
    orbit: { semiMajorAxisAU: 0.9, eccentricity: 0.26, inclinationDeg: 24, nodeDeg: 214, phaseDeg: 170, speed: 0.63 },
    diameterKm: null, velocityKmS: null, currentDistanceAU: null, approachDistanceAU: null, color: 0xc4976c, size: 0.095,
  },
  {
    id: 'neo-demo-004', name: 'NEO · VEGA CROSSING', dataType: 'simulated', source: null,
    description: 'Objeto demonstrativo que cruza visualmente a região da órbita terrestre em uma geometria inclinada.',
    orbit: { semiMajorAxisAU: 1.56, eccentricity: 0.42, inclinationDeg: 16, nodeDeg: 286, phaseDeg: 246, speed: 0.29 },
    diameterKm: null, velocityKmS: null, currentDistanceAU: null, approachDistanceAU: null, color: 0x987558, size: 0.125,
  },
  {
    id: 'neo-demo-005', name: 'NEO · ORION DRIFT', dataType: 'simulated', source: null,
    description: 'Exemplo visual de órbita alongada; o nome é um identificador de demonstração e não um nome oficial.',
    orbit: { semiMajorAxisAU: 1.23, eccentricity: 0.49, inclinationDeg: 31, nodeDeg: 52, phaseDeg: 309, speed: 0.38 },
    diameterKm: null, velocityKmS: null, currentDistanceAU: null, approachDistanceAU: null, color: 0xb88a67, size: 0.105,
  },
];

export const DATA_TYPE_LABELS = {
  simulated: 'DADO SIMULADO · DEMONSTRATIVO',
  real: 'DADO REAL · FONTE VALIDADA',
  illustrative: 'ELEMENTO ILUSTRATIVO',
};

export const NOT_AVAILABLE = 'não disponível';
