# Validação da adaptação — 26/11/2026

A implementação do catálogo, cena, contratos, painel, API e modelo SBDB integrado foi validada. O artefato `sbdb-reconstructed-v1` está disponível, é verificado por hash e foi avaliado com ground truth da SBDB. O sistema opera com dados NASA/JPL e inferência real local.

## Ambiente executado

Sandbox Ubuntu; Node.js 22.23.4, pnpm 11.25.0 e Python 3.12.3. Three.js 0.180.0 e Vite 7.2.2. Dependências Python instaladas no `.venv` conforme `backend/requirements.txt`. Os diagnósticos do projeto estão registrados para JavaScript, HTML, CSS, JSON, Python e TypeScript. O analisador Python inicialmente não resolvia dependências do ambiente virtual; foi adicionada configuração de projeto, e a verificação executável foi feita por pytest e compilação. Não se afirma uma checagem estática Python completamente limpa.

## Comandos e resultados finais

`pnpm test`: **36 testes aprovados, zero falhas**. Evidência: [js-tests.txt](validation/js-tests.txt). Cobre oito features/unidades, tipos/NaN/Infinity/ausentes/extras, elegibilidade, fonte/época, demo sem fetch, URL ausente, resposta legada/moderna, 400/429/500/503, falha de rede/JSON, timeout, deduplicação e cancelamento individual, seleção obsoleta, TTL, versão, cache por ID+hash e health degradado. Cobre ainda seleção determinística com >32/menos32, sem padding, hash do snapshot, órbitas/IDs/geometria compartilhada, limite da cena, ausência de rede no loop e textos científicos/acessibilidade.

`.venv/bin/python -m pytest -q backend/tests`: **114 testes aprovados**. Evidência: [python-tests.txt](validation/python-tests.txt). Cobre health/predict, schema rigoroso, relações orbitais, tipos e não finitos, payload 16 KiB, CORS/origem, 429/Retry-After, deadline e concorrência preservada após timeout, erros JSON/logs minimizados, loader por hash antes de desserializar, sklearn/features/escopo, classes binárias, score genuíno ou nulo, saída incompatível rejeitada, métricas/zero5xx e PSI com condição de ground truth para retreino. Modelos temporários e `FakeModel` são exclusivamente fixtures de teste; a inferência padrão usa `sbdb-reconstructed-v1`.

`.venv/bin/python tests/run_http_integration.py`: passou em servidores WSGI HTTP reais, locais, temporários e encerrados ao final. [http-integration.json](validation/http-integration.json) e [http-integration.txt](validation/http-integration.txt) registram health 200 com modelo carregado, predict 200 com inferência, extras 400 e CORS não autorizado 403. O cliente JavaScript consumiu Flask com fixture explícita `test-only`, normalizou prediction/score/version e reutilizou o cache. Isso valida o contrato HTTP e a integração do artefato carregado; as métricas de qualidade estão registradas no metadata do modelo.

`python3 scripts/validate_delivery.py`: passou. [data-validation.txt](validation/data-validation.txt) registra SHA-256 do snapshot, hashes das três respostas raw, os 32 IDs reais, ordenação, fonte, unidades, época e reprodução da seleção sem rede.

`python3 -m compileall -q backend scripts tests/run_http_integration.py`: passou, sem erro de sintaxe. `.venv/bin/python -m backend.metrics_cli --help` e `.venv/bin/python -m backend.psi_cli --help`: interfaces de módulo passaram. Uma invocação inicial direta de `backend/psi_cli.py` falhou por import relativo; foi corrigida para `python -m backend.psi_cli`, o comando documentado.

`env -u VITE_ML_API_URL pnpm build`: passou com Vite 7.2.2 em 1,16 s, sem backend ou variável ML. [build.txt](validation/build.txt) registra o build com 20 módulos transformados. Saída: `dist/index.html`, CSS, módulo principal e chunk compartilhado Three.js; o ZIP inclui esse `dist/`. Não se afirma publicação da adaptação: checkpoint e publicação são ações separadas.

Após o Easter Egg de zoom, `pnpm test` passou com **32 testes, zero falhas** e `env -u VITE_ML_API_URL pnpm build` passou com Vite 7.2.2 e 21 módulos transformados. A cobertura nova verifica `ZOOM_THRESHOLD=0.85` no afastamento até `maxDistance`, amostragem por canvas off-screen da frase exata, partículas invisíveis antes do gatilho, interpolação parcial, `MAX_OPACITY=0.55`, retorno suave ao estado oculto e descarte de recursos. A implementação está descrita em [ZOOM_SIGNATURE.md](ZOOM_SIGNATURE.md). A verificação visual manual em navegador não foi repetida neste fork porque o navegador local está desabilitado; a validação estrutural e de build foi executada.

## Coleta e auditoria NASA/JPL

A coleta real foi executada com `python3 scripts/collect_catalog.py`, sequencialmente, em 26/11/2026 entre 19:21:17 e 19:21:43 UTC. A fonte devolveu 2.554 PHAs; 2.554 eram elegíveis. Seleção dos primeiros 32 SPK IDs numéricos; 2.522 descartados somente por estarem fora do limite visual. Metadados, URLs, horários e motivos por ID estão no manifesto; bytes originais estão em `data/raw/`. O frontend serve somente 32 objetos, sem o catálogo completo.

```text
sha256:0ceaf201c239ae31c76f98f9fc82478ef138357cfc2598a1048f9c84ba7dcdd7
```

IDs finais:

```text
20001566 20001620 20001862 20001981 20002101 20002102 20002135 20002201
20002340 20003122 20003200 20003361 20003362 20003671 20003757 20004015
20004034 20004179 20004183 20004450 20004486 20004581 20004660 20004769
20004953 20005011 20005189 20005604 20005693 20006037 20006239 20006489
```

## Interface e navegação verificadas

Antes da revisão final, o navegador foi usado para verificar o modo normal com 32 registros, demo separado com cinco objetos inelegíveis para ML, seleção por teclado e raycasting, controles de pausa/velocidade/toggles, painel de fonte/época/hash e estado offline sem quebrar a cena. Capturas em 1440×900 e 390×844 estão em [desktop.png](validation/screenshots/desktop.png) e [mobile.png](validation/screenshots/mobile.png). A posição propagada e sua data de referência aparecem na UI, com aviso de aproximação não operacional. Não se afirma auditoria completa com todas as tecnologias assistivas; foi conferido o contrato de teclado, foco, texto e `aria-live="polite"`.

## Revisão de código e correções

Foi executada uma revisão independente somente leitura contra o PDF e plano. [code-review.md](validation/code-review.md) resume os resultados. Não encontrou bloqueio na cena/catálogo/separação de rótulos/fallback. Apontou README desatualizado, classe backend potencialmente incompatível e cache não limpo após health degradado. Foram corrigidos e rechecados os caminhos afetados. A chave de cache agora inclui ID+versão+hash, e o agregado de métricas também exige zero5xx.

## Métricas e limites não certificados

`.venv/bin/python -m backend.metrics_cli docs/validation/http-api.jsonl` gerou [http-metrics.json](validation/http-metrics.json) sobre **quatro chamadas de teste** a predict. Erros inesperados: zero. p95 observado: aproximadamente 0,54 ms de processamento interno, não latência ponta a ponta ou benchmark de produção. A verificação manual atual retornou `/health` 200 com `model_loaded: true` e `/predict` 200 com inferência real, versão `sbdb-reconstructed-v1` e score probabilístico.

PSI foi verificado em testes de identidade e deslocamento, com fixtures sintéticas explicitamente de teste e sem alegar dados reais de drift. PSI >0,20 sozinho não recomenda retreino; exige também declaração de avaliação independente com labels reais. O modelo integrado foi avaliado em holdout estratificado de 8.671 registros: acurácia 0,9407, precisão PHA 0,45, recall PHA 0,0176, F1 PHA 0,0338 e ROC AUC 0,8508. Esses números pertencem ao modelo reconstruído nesta entrega, não ao binário histórico do documento original.

## Pacote e dependência externa

O empacotador `python3 scripts/package_delivery.py` inclui fonte, build, snapshot, raw de auditoria, manifesto, fallback separado, PDF original, documentação, testes, capturas e o artefato `backend/models/pha-sbdb-reconstructed-v1.joblib` com seus metadados e hashes. Exclui `.git`, `node_modules`, `.venv`, caches, ambientes privados e logs operacionais. Acrescenta `SHA256SUMS.txt` para cada arquivo; verifica CRC e SHA-256 internos e gera checksum externo do ZIP. O resultado real é registrado em `validation/package.txt` na preparação final.

**Limitação:** o modelo é uma reconstrução treinada a partir da SBDB e não deve ser confundido com uma API de risco operacional. A baixa recuperação da classe PHA deve orientar a UX; novas versões exigem nova coleta, avaliação, hash e registro. O catálogo e o renderer continuam operacionais mesmo se a API ML for desligada.
