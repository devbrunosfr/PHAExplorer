# PHA & Explorer — Asteroid Impact Intelligence

Adaptação do projeto existente em Three.js para explorar o Sol, a Terra e **32 asteroides reais oficialmente classificados como PHA pela NASA/JPL**, com órbitas individualizadas, catálogo auditável, painel de classificação orbital assistida por ML e API Flask integrada ao modelo treinado neste projeto. A identidade visual e os controles 3D foram preservados.

**Modelo de IA:** o projeto inclui `sbdb-reconstructed-v1`, um `HistGradientBoostingClassifier` treinado com rótulos oficiais da NASA/JPL SBDB. Ele é um modelo reproduzível desta entrega, não o binário histórico descrito no documento de referência. O artefato, metadados, hashes, conjunto de treinamento e métricas estão no projeto; a API inicia com o modelo carregado por padrão.

## Executar o frontend

Requisitos: Node.js 22.12 ou superior compatível com Vite 7, pnpm **11.25.0** e navegador com WebGL. Na pasta extraída:

```bash
pnpm install --frozen-lockfile
pnpm dev
```

Abra `http://localhost:3000`. A configuração padrão não exige backend nem credencial. Não abra `index.html` diretamente por `file://`: módulos ES e leitura do snapshot exigem servidor HTTP.

```bash
pnpm test
pnpm validate:data
pnpm build
pnpm preview
```

`pnpm dev` e `pnpm preview` usam a mesma porta; pare um antes de iniciar o outro. O ZIP inclui `dist/` pronto: para servir somente o build sem instalar Node, execute `python3 -m http.server 3000 --directory dist`. Não há proxy Flask nesse servidor estático. Após instalar dependências ou usando `dist/`, a visualização não precisa consultar a NASA nem o serviço ML. Não existe service worker para instalar a aplicação offline; a fonte externa é opcional e tem fallback de sistema.

## Executar a API Flask

Na raiz, com Python 3.11 ou 3.12:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python -m pytest backend/tests -q
.venv/bin/gunicorn --bind 127.0.0.1:5001 'backend.app:create_app()'
```

Com a configuração padrão, `GET http://127.0.0.1:5001/health` responde `200` com `status: ok`, `model_loaded: true` e versão `sbdb-reconstructed-v1`. Um `POST /predict` com vetor válido executa inferência real no artefato verificado. Se o operador substituir ou remover os arquivos/pins, o serviço entra em `degraded` e retorna `503 model_unavailable` até que o artefato seja corrigido.

Para integrar localmente, copie `.env.example` para `.env` e configure:

```dotenv
VITE_ML_API_URL=/api/ml
```

Reinicie o Vite. Seu proxy encaminha `/api/ml/health` e `/api/ml/predict` para Flask em `127.0.0.1:5001`, removendo o prefixo. Para outro destino, exporte `ML_PROXY_TARGET` no ambiente do processo Vite. O proxy é exclusivo de desenvolvimento: não existe no build estático ou em `pnpm preview`.

Para uma API externa, configure `VITE_ML_API_URL=https://seu-host/caminho-base`, sem incluir `/predict`, e gere novamente o build. O serviço precisa expor `/health` e `/predict` sob essa base e autorizar explicitamente a origem do frontend. HTTP é aceito pelo cliente somente para localhost. **Variáveis `VITE_*` são públicas; não coloque tokens ou segredos nelas.**

## Publicação online (Vercel)

O site publicado em **https://pha-explorer.vercel.app** usa o build de produção com o `.env.production` versionado:

```dotenv
VITE_ML_API_URL=/api/ml
```

Assim o painel **CLASSIFICAÇÃO ORBITAL ASSISTIDA POR ML** chama a API ML na mesma origem, sem depender de Flask local:

```text
GET  https://pha-explorer.vercel.app/api/ml/health
POST https://pha-explorer.vercel.app/api/ml/predict
```

As funções Python da Vercel estão em `api/ml/health.py` e `api/ml/predict.py`. Elas usam `backend/ml_serverless_runtime.py`, que executa em Python puro as árvores exportadas em `backend/serverless/pha-sbdb-reconstructed-v1.trees.json` (SHA-256 fixado no runtime e conferido antes do uso). O JSON é gerado do artefato `pha-sbdb-reconstructed-v1.joblib` verificado por `scripts/export_serverless_model.py`; o runtime não instala scikit-learn/numpy na Vercel e reproduz `prediction` e `score` probabilístico do Flask. Para regerar e verificar localmente:

```bash
pnpm ml:export
pnpm ml:verify
pnpm ml:verify:online
```

O último comando confere a API publicada (`/api/ml/health`, `/api/ml/predict`, CORS, validação e build servido) sem depender de Flask ou scikit-learn; a evidência da última verificação está em [docs/validation/ml-online-verification.json](docs/validation/ml-online-verification.json).

O runtime aplica o mesmo contrato de validação, limite de 16 KiB, CORS restrito (`ALLOWED_ORIGINS` padrão `http://localhost:3000` mais a própria origem do site), rate limit por instância e respostas JSON de erro. O `health` retorna `status: ok`, `model_loaded: true`, `available: true`, `model_available: true` e `model_version: sbdb-reconstructed-v1`. O `predict` retorna também `model_name`, `threshold` (0.5, metadado informativo), `score` e `inference_timestamp`, preenchendo a lista do painel ML que antes exibia “não disponível”.

## Modelo e integridade do artefato

Consulte [backend/README.md](backend/README.md) e [docs/API_CONTRACT.md](docs/API_CONTRACT.md). O artefato padrão está em `backend/models/` e os pins estão no `backend/.env.example` e no `backend/registry.json`. O backend não carrega dotenv automaticamente: exporte variáveis do ambiente de Gunicorn ou use `create_app(config)` para trocar o artefato.

O JSON de metadados declara o SHA-256 do artefato, versão exata de scikit-learn, ordem `e,a,i,om,w,ma,q,per`, nome, versão, fonte, divisão de treino/teste, métricas e o limiar informativo `threshold: 0.5` (o estimador atribui PHA quando a probabilidade de PHA supera 0,5; o threshold não altera o score nem é aplicado pelo backend). Modelo/hash/metadados incompatíveis deixam health degradado. Nunca altere os metadados para fingir compatibilidade.

`joblib`/pickle pode executar código ao desserializar. Use somente arquivos de operador confiável, em caminhos protegidos, com hashes obtidos fora de banda. Não existe upload de modelo. CORS exige origens explícitas; o limitador é por IP de conexão, em memória por processo. O deadline limita a espera, não interrompe à força uma chamada Python já bloqueada. A implantação com vários workers ou proxy exige rate limit compartilhado e confiança de proxy configurados na infraestrutura.

## Snapshot e seleção reproduzível

Coleta real em **26/11/2026**, finalizada às **19:21:43 UTC**, via [NASA/JPL SBDB Query API](https://ssd-api.jpl.nasa.gov/doc/sbdb_query.html). Foram recebidos 2.554 registros com `sb-kind=a`, `sb-group=pha`, `sort=spkid` e `full-prec=true`. Todos passaram as validações; os primeiros 32 SPK IDs numericamente ordenados foram selecionados. Os 2.522 restantes foram excluídos apenas pelo limite visual, com motivo individual registrado no manifesto. Isso não é ranking de perigo ou proximidade.

```text
sha256:0ceaf201c239ae31c76f98f9fc82478ef138357cfc2598a1048f9c84ba7dcdd7
```

`public/data/asteroids.snapshot.json` contém somente os 32 objetos; `public/data/asteroids.manifest.json` registra consultas, filtros, IDs, unidades, épocas, contagens e descartes. `data/raw/` guarda três respostas paginadas originais e seus hashes para auditoria. `data/snapshot/` é a cópia embutida usada se a leitura dos arquivos locais falhar. O catálogo contém somente PHAs reais; nenhum registro não real completa um catálogo insuficiente.

```bash
# Sem rede: conferir bytes, IDs, fontes, épocas e reproduzir a seleção
python3 scripts/validate_delivery.py

# Regerar snapshot a partir das respostas raw guardadas
pnpm catalog:replay

# Nova coleta real, sequencial, com retentativas limitadas
pnpm catalog:collect
```

Uma nova coleta modifica os dados e o hash; faça conscientemente, valide e gere novamente o build. O catálogo entregue é um snapshot datado, não consulta astronômica contínua nem efeméride operacional. O frontend não consulta diretamente a NASA/JPL e nunca renderiza o catálogo completo.

## Dados, órbitas e rigor científico

As oito features são `e` (adimensional), `a` e `q` (UA), `i`, `om`, `w`, `ma` (graus) e `per` (dias). A época orbital é dia juliano **TDB**. O contrato rejeita strings, booleanos, valores ausentes, extras, não finitos, unidades incorretas e relações inconsistentes. MOID, H e rótulo oficial são metadados, nunca entram no vetor de inferência.

Identidade e elementos orbitais dos 32 asteroides são reais. Forma, cor, textura, tamanho e marcadores são **representações artísticas**, não fotografias nem escala física. As órbitas usam os elementos de cada objeto; a posição é propagada aproximadamente por Kepler de dois corpos usando época, anomalia média, período e data da simulação. A interface declara a data de referência e a aproximação; a passagem TDB/UTC é aproximada, sem correções relativísticas ou perturbações planetárias. A velocidade de simulação é didática, não tempo real.

PHA é um rótulo publicado pelo catálogo, **não uma previsão de colisão**. Predição ML e PHA oficial permanecem separados. Score é saída de classificação, não probabilidade de impacto ou dano. Campos físicos ausentes aparecem como “não disponível”. Distância atual, aproximação futura e MOID não são intercambiáveis.

O holdout estratificado do modelo desta entrega contém 8.671 registros: acurácia **0,9407**, precisão PHA **0,4500**, recall PHA **0,0176**, F1 PHA **0,0338** e ROC AUC **0,8508**. O recall baixo e a classe PHA minoritária exigem uso educacional; a saída não é previsão de impacto nem decisão operacional. As métricas foram calculadas sobre rótulos oficiais da SBDB e estão reproduzidas no metadata do artefato.

## Controles e acessibilidade

Arraste para orbitar, use roda/pinça para zoom e selecione Sol, Terra ou asteroides por clique/toque ou lista acessível. **Focar objeto**, duplo clique e **Visão inicial** controlam a câmera. O dock preserva pausa, velocidade, órbitas, rótulos, marcadores e rotação automática. A lista permite selecionar qualquer um dos 32 por teclado; os rótulos completos da cena são limitados a um subconjunto e à seleção. O painel ML usa `aria-live="polite"`, texto além de cor e carregamento não bloqueante. Movimento reduzido e fallback WebGL são preservados.

## Testes e observabilidade

```bash
pnpm test
.venv/bin/python -m pytest -q backend/tests
.venv/bin/python tests/run_http_integration.py
python3 scripts/validate_delivery.py
pnpm build
```

O teste HTTP é finito, usa portas locais temporárias e encerra os servidores. Os testes unitários ainda usam estimadores temporários apenas para cobrir erros, timeout e contratos; a execução padrão do backend carrega o artefato SBDB verificado. Os testes do loader usam artefatos temporários para validar rejeição de hashes incompatíveis.

Logs JSONL minimizados contêm identificador, status, latência, versão e tipo de teste, sem IP, vetor orbital ou corpo. `python -m backend.metrics_cli arquivo.jsonl` calcula p50/p95/p99 e erros; `python -m backend.psi_cli --baseline baseline.csv --current current.csv` calcula PSI. Retreino só pode ser recomendado com drift e queda de desempenho confirmada por avaliação independente com labels reais. O treinamento pode ser reproduzido com `python3 scripts/train_sbdb_model.py --refresh`.

Veja [docs/VALIDATION.md](docs/VALIDATION.md) para comandos/resultados, [docs/DECISIONS.md](docs/DECISIONS.md) para decisões ambíguas e [docs/UI_STATES.md](docs/UI_STATES.md) para estados. Evidências estão em `docs/validation/`.

## Easter Egg de autoria no zoom

O módulo isolado `js/zoomSignature.js` revela sutilmente a constelação `Projeto de Bruno Soares` quando o usuário **afasta** o zoom até os últimos 15% do limite, entre 85% e 100% da distância máxima dos `OrbitControls`. Em estado normal, as partículas ficam distribuídas aleatoriamente e invisíveis; no afastamento máximo, fazem uma transição suave para coordenadas obtidas de texto desenhado em canvas 2D off-screen, com cintilação e opacidade máxima de 0,55. A frase ocupa agora uma faixa um pouco maior na região superior, sem cortes. A camada é anexada à câmera, calcula o enquadramento conforme a viewport e não interfere nas órbitas, no raycasting, nos labels, no catálogo ou em chamadas de rede. Os ajustes `ZOOM_THRESHOLD`, `STAR_DENSITY`, `MAX_OPACITY` e `OFFSET_POSITION` ficam expostos no topo do módulo. Detalhes: [docs/ZOOM_SIGNATURE.md](docs/ZOOM_SIGNATURE.md).

## Estrutura

`js/` mantém cena, câmera, corpos, interações e UI e acrescenta contrato/serviço/apresentação ML, catálogo e mecânica orbital. `backend/` reúne Flask, schema, loader, registro e MLOps. `scripts/` faz coleta e validação. `tests/` e `backend/tests/` verificam frontend/backend. `public/data/` serve somente o snapshot final e o manifesto; `data/raw/` é auditoria offline. `dist/` é o build estático incluído no ZIP. `plan.md` registra o plano apresentado antes de implementar.

## Fontes

Documentação e decisões de aquisição em [docs/SOURCES.md](docs/SOURCES.md). Fontes oficiais principais: [SBDB Query](https://ssd-api.jpl.nasa.gov/doc/sbdb_query.html), [SBDB Filters](https://ssd-api.jpl.nasa.gov/doc/sbdb_filter.html), [CNEOS PHA](https://cneos.jpl.nasa.gov/glossary/PHA.html) e [NASA NEOs](https://science.nasa.gov/solar-system/asteroids/near-earth-objects/). Dependências principais: Three.js **0.180.0**, Vite **7.2.2** e Flask; versões Python fixadas em `backend/requirements.txt`.

## Assistente do Observatório (Ollama)

O botão **Assistente** abre um chat integrado à página, preservando a cena Three.js e o histórico enquanto o painel é fechado. A API conversacional é separada da API ML existente:

```text
GET  /api/assistant/health
POST /api/assistant/chat
```

O frontend chama somente a API Flask por `/api/assistant`; o backend consulta `data/assistant/pha_explorer_knowledge.sqlite3` e, quando `OLLAMA_MODEL` está configurado, envia ao Ollama a pergunta, um contexto limitado (resposta base, até dois documentos resumidos e até dois registros) e o histórico confiável da conversa. O navegador nunca acessa a porta do Ollama. A base foi gerada das três respostas brutas preservadas da SBDB e contém 2.554 registros, 19 campos por resposta, aliases derivados dos nomes/designações/SPK IDs e 21 documentos do projeto. Ela preserva nulos e a data/proveniência do snapshot; não é todo o conteúdo da SBDB nem uma consulta em tempo real.

O escopo é decidido pela intenção da frase, não por uma palavra isolada: pedidos de política, receitas, programação ou armas/explosivos são recusados com gentileza mesmo que citem Terra ou Sol, e o assistente oferece uma pergunta de astronomia em vez de responder fora do tema. Marcadores de abuso são comparados como palavras inteiras ("dan" não casa "estudando"). Saudações, agradecimentos, "quem é você", ajuda e "explica de um jeito mais simples" são tratados como conversa. Perguntas como "qual o diâmetro dele?" usam os objetos da resposta anterior, comparações dizem qual objeto é maior e contagens são feitas no banco local. Erros de digitação comuns são tolerados, nomes ausentes do banco PHA são avisados e "crie o apophis" adiciona o objeto à cena sem exigir a palavra "cena" ou "3D".

O assistente reconhece nome completo, `pdes`, designação provisória presente no registro e SPK ID. Os cartões mostram os 19 campos consultados, incluindo classe NEO/PHA, época, elementos orbitais, período, diâmetro, H e MOID. Os 2.554 registros podem ser pesquisados, mas a cena continua exibindo somente 32; resultados fora da cena não recebem ação de foco. O chat explica Sol e Terra, conteúdo e controles da cena, escala, parâmetros orbitais, PHA, MOID, dados ausentes, Ollama e status do ML. As cinco sugestões iniciais cobrem identificação, PHA/risco, números orbitais, cena/controles e classificação ML/score.

Perguntas sobre “mais perigosos” retornam os cinco menores MOIDs conhecidos da base local, ordenados geometricamente. PHA é uma classificação de monitoramento. MOID não informa uma aproximação futura ou uma probabilidade de colisão. Perguntas por distância atual são respondidas como dado indisponível porque a coleta não traz efemérides operacionais.

O banco já vem incluído no pacote. Para reconstruí-lo dos arquivos raw guardados, sem consultar a rede:

```bash
pnpm assistant:db
```

O comando valida hashes, assinaturas, campos e contagens antes de substituir o SQLite. `GET /api/assistant/health` é público e minimizado: informa `database_ready`, `ollama_configured`, `ollama_reachable` e `model_available` sem expor URL, nome do modelo, chaves ou contagens do catálogo. Com `OLLAMA_MODEL` ausente, `ollama_configured` é `false` e o assistente opera somente com regras e dados locais; nenhum modelo é chamado.

Para habilitar o modelo local, confirme que o modelo escolhido aparece em `ollama list`. Inicie o backend com as variáveis definidas no mesmo terminal:

```bash
export OLLAMA_BASE_URL=http://127.0.0.1:11434
export OLLAMA_MODEL=llama3.2
.venv/bin/gunicorn --bind 127.0.0.1:5001 'backend.app:create_app()'
```

Em outro terminal, inicie o frontend com `pnpm dev --host 127.0.0.1` e abra `http://localhost:3000`. O servidor estático `run-offline.sh`/`.bat` só serve a cena compilada e não inicia o backend; o chat integrado exige Flask e o proxy do Vite. `GET /api/assistant/health` expõe o estado de configuração do modelo sem sondar o Ollama. Sem Ollama, o fallback local continua respondendo perguntas cobertas pela lógica do projeto.

A função Vercel `api/assistant/chat.py` aplica a mesma proteção do Flask: origem permitida (allowlist `ALLOWED_ORIGINS` mais a própria origem do site), CORS e limite de requisições por IP (`ASSISTANT_RATE_LIMIT_REQUESTS`, padrão 30 por `RATE_LIMIT_WINDOW_SECONDS`), retornando HTTP 403 para origem proibida e HTTP 429 com `Retry-After` acima do limite. Em serverless o limite é por instância; para um limite compartilhado, configure o firewall/WAF da Vercel. O histórico do navegador é tratado como não confiável: falas do assistente enviadas pelo cliente nunca são repassadas ao modelo como verdade, e a pergunta atual não é duplicada no histórico.

O assistente distingue PHA de probabilidade de impacto, preserva campos ausentes como “não disponível” e mostra a origem NASA/JPL e a data do snapshot. Os 32 PHAs são a seleção usada pela visualização, não o catálogo completo nem dados em tempo real. A visualização 3D é decorativa; as ações só podem focar objetos carregados nela.

## Instalação local pelo notebook

O notebook [`notebooks/01_setup_local_offline.ipynb`](notebooks/01_setup_local_offline.ipynb) prepara uma instalação local reproduzível. Execute-o uma vez com internet para criar `.venv`, baixar as wheels Python, instalar o frontend, validar o snapshot, fazer o build e baixar o modelo Ollama escolhido. Depois, as dependências Python são reinstaladas com `--no-index` a partir de `.offline-cache/wheels`, e o projeto pode ser iniciado sem internet.

Abra o notebook na raiz do projeto:

```bash
python3 -m pip install jupyterlab
python3 -m jupyter lab notebooks/01_setup_local_offline.ipynb
```

Depois da primeira preparação, execute com `PHA_EXPLORER_OFFLINE=1` para impedir consultas ao índice Python, ao registry npm e ao download do Ollama:

```bash
PHA_EXPLORER_OFFLINE=1 python3 -m jupyter lab notebooks/01_setup_local_offline.ipynb
```

O notebook inicia o Flask em `http://127.0.0.1:5001`, o frontend em `http://localhost:3000` e o Ollama em `http://127.0.0.1:11434`. O Ollama precisa estar instalado no computador. O modelo não é distribuído no ZIP; a célula de preparação baixa-o uma única vez e o Ollama mantém o cache local. Sem Ollama, o assistente continua funcionando com o fallback determinístico do catálogo.
