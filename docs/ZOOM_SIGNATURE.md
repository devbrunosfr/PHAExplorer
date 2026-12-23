# Easter Egg de zoom — by: Bruno Soares

## Integração

A cena usa `OrbitControls` em `js/camera.js`; o controle normaliza a distância entre `minDistance` e `maxDistance`, e `main.js` define `maxDistance = 110`. O campo estelar comum é criado em `js/scene.js` como uma nuvem Three.js de 1.300 pontos. Para não alterar raycasting, órbitas, seleção, labels ou o starfield compartilhado, a assinatura vive em `js/zoomSignature.js` como um `THREE.Points` independente anexado à câmera.

`main.js` apenas instancia o módulo depois que a câmera e sua proporção foram dimensionadas, atualiza a distância após `controls.update()` uma vez por frame e encaminha novos tamanhos da viewport para `updateTargets()`. No encerramento, o módulo remove e libera sua geometria/material. Não há rede, criação de elementos DOM por frame ou alterações na simulação orbital.

## Comportamento

A frase exata é `by: Bruno Soares`. Um canvas 2D off-screen de 960×210 px desenha o texto com uma família geométrica limpa, lê `getImageData()` e amostra pixels preenchidos usando espaçamento configurável. Cada ponto começa em uma posição pseudoaleatória estável dentro do campo, invisível por `opacity = 0`. Isso impede que o padrão seja legível em zoom normal ou intermediário.

A distância é convertida em progresso de afastamento: `0` em `minDistance` e `1` em `maxDistance`. A revelação começa em `ZOOM_THRESHOLD = 0.85`, portanto acontece quando o usuário afasta a câmera nos últimos 15% do limite; `smoothstep` interpola os pontos e o mesmo cálculo reverso desfaz a formação ao aproximar novamente. Em 100% do afastamento, a opacidade é `MAX_OPACITY = 0.55`, dentro do limite solicitado de 0.45–0.65. A frase usa uma composição ligeiramente menor na parte superior, sem cortes. O brilho tem uma cintilação pequena por fase de partícula, usa a mesma família cromática azul-clara do campo e tamanho de 1.55 px, sem linhas conectando os pontos.

A camada é posicionada em coordenadas locais da câmera, em uma região superior da viewport e ocupando 92% da largura útil; o cálculo considera o `fov` e o `aspect`, portanto a frase cabe em desktop e mobile. `OFFSET_POSITION` permite ajuste fino sem modificar a composição.

## Constantes públicas

```js
ZOOM_THRESHOLD = 0.85
STAR_DENSITY = 7
MAX_OPACITY = 0.55
OFFSET_POSITION = { x: 0, y: 0 }
```

Essas constantes ficam no topo de `js/zoomSignature.js` e podem ser ajustadas sem tocar no loop principal. O módulo exporta também funções puras de progresso e amostragem para testes.

## Validação

`tests/zoomSignature.test.js` verifica normalização do zoom, limiar, coordenadas amostradas por canvas, estado invisível, opacidade máxima, interpolação parcial, reversão e liberação dos recursos. A suíte total JavaScript passou com 32 testes e zero falhas; o build de produção passou sem `VITE_ML_API_URL`.
