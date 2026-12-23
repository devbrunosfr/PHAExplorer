# Validação da adaptação — 26/11/2026

A implementação do catálogo, cena, contratos, painel, API e modelo SBDB integrado foi validada. O artefato `sbdb-reconstructed-v1` está disponível, é verificado por hash e foi avaliado com ground truth da SBDB. O sistema opera com dados NASA/JPL e inferência real local.

## Atualização — 23/12/2026: ML online e remoção da demonstração

O modo “Demonstração separada · 5 exemplos” foi removido por completo (dados, opção de UI, lógica, testes e documentação). O seletor de catálogo agora oferece apenas “Temporária · solicitações” e “PHA oficiais · 32 reais”. `node --test tests/*.test.js` passou com **39 testes, zero falhas** em Node.js v24.22.2; `python -X utf8 scripts/validate_delivery.py` passou.

O painel **CLASSIFICAÇÃO ORBITAL ASSISTIDA POR ML** agora usa a API ML publicada na mesma origem do site. O build de produção versionado em `.env.production` define `VITE_ML_API_URL=/api/ml`; as Vercel Functions `api/ml/health.py` e `api/ml/predict.py` usam `backend/ml_serverless_runtime.py`, que executa em Python puro (sem scikit-learn/numpy no runtime) as 68 árvores / 4.148 nós exportadas em `backend/serverless/pha-sbdb-reconstructed-v1.trees.json` (SHA-256 `fa0e86d983dd691da21541deaf05e68951be583b8a17559394b3edd8f3c15985`, fixado e conferido pelo runtime). O exportador é `scripts/export_serverless_model.py`. O hash do artefato joblib permanece `e6ed92263bc5919a9b07ff1bd1a81a9b3356423781efeb5c7ac24655987576cb`; o metadado ganhou o limiar informativo `threshold: 0.5` (`f3c8b894876c5941cf2d7e04ac69ebad3022230e1fc102a70dc0baf533a7a284`), com pins atualizados em `backend/app.py`, `.env.example`, `registry.json`, `.metadata.sha256` e `SHA256SUMS.txt`.

Evidências desta atualização:

- `python -X utf8 scripts/verify_serverless_ml.py`: health OK; 32 objetos do snapshot com 0 divergências e diferença máxima de score `1.11e-16` frente ao `joblib`; 5.000 amostras aleatórias com 0 divergências; validação (JSON inválido, NaN, Content-Type, chave extra, booleano, relação `q` divergente, corpo > 16 KiB), CORS e preflight conferidos. Registro em [serverless-ml.txt](validation/serverless-ml.txt).
- Build local (`pnpm build`, Vite 7.3.8): `dist/assets/index-DIl8hIf6.js` contém `VITE_ML_API_URL:"/api/ml"`, sem o catálogo demonstrativo. Registro em [build.txt](validation/build.txt).
- Publicação: push do commit funcional `a6a13a6` em `main` (o commit posterior apenas atualiza documentação, testes e evidências, republicando o mesmo app); o status Vercel passou a `success` em `2026-12-23T19:05:33Z`. `python -X utf8 scripts/verify_online_ml.py --commit a6a13a6` passou nos **13 checks** (health 200 com `model_loaded: true`, predict 200 com `prediction`/`label`, `score` 0.9460610521309942, `model_version: sbdb-reconstructed-v1`, `threshold: 0.5`, `inference_timestamp`, CORS same-origin e 403 para origem externa, 400 para payloads inválidos, 204 no preflight, 405 em GET, build sem demo e com `/api/ml`). Evidência em [ml-online-verification.json](validation/ml-online-verification.json) e [ml-online-verification.txt](validation/ml-online-verification.txt).
- Navegador (Chromium da sessão) em `https://pha-explorer.vercel.app`: após selecionar `1566 Icarus (1949 MA)`, a seção ML exibiu predição “não PHA”, score 0.9461, modelo, versão, timestamp, limiar 0.5, fonte, consulta e escopo, **sem nenhum “não disponível” na seção ML**; rede com `GET /api/ml/health` 200 e `POST /api/ml/predict` 200 e console sem erros. Os três “não disponível” restantes no painel do objeto são campos físicos não publicados (velocidade, distância atual e aproximação mínima), fora do ML.

Ambiente desta atualização: Windows, Node.js v24.22.2, pnpm 11.25.0, Vite 7.3.8 e Python 3.14.7. Nesta máquina não havia Flask/pytest instalados; a validação Python foi feita com os scripts stdlib acima e comparação direta com o artefato `joblib` via scikit-learn/numpy/joblib disponíveis. A suíte Flask/pytest de 26/11/2026 permanece registrada nas seções históricas abaixo.

## Atualização — 23/12/2026: correções do chatbot

O assistente foi corrigido conforme o prompt de revisão: escopo por intenção (política, receitas, programação e armas são recusados mesmo citando Terra ou Sol), comparação de marcadores por palavras inteiras, conversa social, referências a objetos da resposta anterior, comparação entre asteroides, contagens no banco, diâmetro direto de um objeto, tolerância a erro de digitação, aviso de asteroide ausente do banco PHA e criação na cena sem exigir "cena/3D". Arquitetura: respostas diretas (sem colar documentos), contexto limitado, histórico do servidor como fonte e histórico do navegador não confiável, remoção de `perguntas_leigas_prioritarias`, redação pelo modelo apenas com todos os números preservados, falhas do Ollama registradas sem chaves/dados e novo `SYSTEM_PROMPT` da seção 6.

Resultados reais nesta máquina (Flask 3.1.3 e pytest 9.2.0 instalados em `.venv` local, que não entra no pacote):

- `pytest backend/tests -q`: **173 testes aprovados, zero falhas** (114 existentes + 59 novos). Evidência: [python-tests.txt](validation/python-tests.txt). Os testes novos cobrem cada linha das tabelas 2 e 3 com modelo desligado e com modelo simulado (ligado), além de histórico não confiável, pergunta não duplicada, preservação de números, fallback quando o modelo falha, log sem segredo, health sem modelo, 429 no Flask e na função Vercel, 403 de origem e preflight CORS da função.
- `node --test tests/*.test.js`: **41 testes aprovados, zero falhas** (39 existentes + 2 novos para o histórico do cliente e a tela de login inalterada). Evidência: [js-tests.txt](validation/js-tests.txt).
- `pnpm build` (Vite 7.3.8): 21 módulos, `dist/assets/index-C1XMCflg.js`. Evidência: [build.txt](validation/build.txt).
- Publicação e verificação online (commits `23937fa` e `f3b4870` em `main`, deploy Vercel concluído): `https://pha-explorer.vercel.app/api/assistant/health` retorna 200 JSON com `ollama_configured: true` e `database_ready: true`; `OPTIONS /api/assistant/chat` com origem externa retorna 403 e com a origem do site retorna 204 + CORS; as perguntas online responderam UA (149,6 milhões de km), diâmetro de Apophis (0,34 km), contagem do catálogo (2.554, 340 com diâmetro, 2.214 sem), recusa de política, recusa de arma/explosivo e saudação social. Evidência: [assistant-online.txt](validation/assistant-online.txt).

Três testes existentes precisaram mudar, somente nos pontos afetados pelas correções: (1) `test_ollama_receives_complete_record_relevant_documents_and_authoritative_base` agora verifica que `perguntas_leigas_prioritarias` **não** vai no contexto, que o novo prompt usa "conhecimento consolidado" e que uma redação do modelo sem os números da resposta base é descartada; (2) `test_two_turn_history_rewrites_reference_and_reaches_ollama` passou a exigir que falas do assistente vindas do navegador **não** sejam repassadas ao modelo; (3) `test_ranking_and_out_of_scope_questions_do_not_call_ollama` virou `test_refusals_and_clarifications_do_not_call_ollama`, pois rankings agora podem passar pelo modelo (a redação é validada) enquanto recusas de abuso e conversa social continuam determinísticas.

O script histórico `tests/run_http_integration.py` pressupõe um champion ausente (`model_loaded: false`) e por isso falha nesta entrega, em que o artefato `sbdb-reconstructed-v1` está carregado por padrão; ele não foi alterado nem usado como evidência desta atualização.

## Ambiente executado

Sandbox Ubuntu; Node.js 22.23.4, pnpm 11.25.0 e Python 3.12.3. Three.js 0.180.0 e Vite 7.2.2. Dependências Python instaladas no `.venv` conforme `backend/requirements.txt`. Os diagnósticos do projeto estão registrados para JavaScript, HTML, CSS, JSON, Python e TypeScript. O analisador Python inicialmente não resolvia dependências do ambiente virtual; foi adicionada configuração de projeto, e a verificação executável foi feita por pytest e compilação. Não se afirma uma checagem estática Python completamente limpa.

## Comandos e resultados finais

`pnpm test`: **36 testes aprovados, zero falhas**. Evidência: [js-tests.txt](validation/js-tests.txt). Cobre oito features/unidades, tipos/NaN/Infinity/ausentes/extras, elegibilidade, fonte/época, rejeição de dados não reais sem fetch, URL ausente, resposta legada/moderna, 400/429/500/503, falha de rede/JSON, timeout, deduplicação e cancelamento individual, seleção obsoleta, TTL, versão, cache por ID+hash e health degradado. Cobre ainda seleção determinística com >32/menos32, sem padding, hash do snapshot, órbitas/IDs/geometria compartilhada, limite da cena, ausência de rede no loop e textos científicos/acessibilidade.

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

Antes da revisão final, o navegador foi usado para verificar o modo normal com 32 registros, seleção por teclado e raycasting, controles de pausa/velocidade/toggles, painel de fonte/época/hash e estado offline sem quebrar a cena. Capturas em 1440×900 e 390×844 estão em [desktop.png](validation/screenshots/desktop.png) e [mobile.png](validation/screenshots/mobile.png). A posição propagada e sua data de referência aparecem na UI, com aviso de aproximação não operacional. Não se afirma auditoria completa com todas as tecnologias assistivas; foi conferido o contrato de teclado, foco, texto e `aria-live="polite"`.

## Revisão de código e correções

Foi executada uma revisão independente somente leitura contra o PDF e plano. [code-review.md](validation/code-review.md) resume os resultados. Não encontrou bloqueio na cena/catálogo/separação de rótulos/fallback. Apontou README desatualizado, classe backend potencialmente incompatível e cache não limpo após health degradado. Foram corrigidos e rechecados os caminhos afetados. A chave de cache agora inclui ID+versão+hash, e o agregado de métricas também exige zero5xx.

## Métricas e limites não certificados

`.venv/bin/python -m backend.metrics_cli docs/validation/http-api.jsonl` gerou [http-metrics.json](validation/http-metrics.json) sobre **quatro chamadas de teste** a predict. Erros inesperados: zero. p95 observado: aproximadamente 0,54 ms de processamento interno, não latência ponta a ponta ou benchmark de produção. A verificação manual atual retornou `/health` 200 com `model_loaded: true` e `/predict` 200 com inferência real, versão `sbdb-reconstructed-v1` e score probabilístico.

PSI foi verificado em testes de identidade e deslocamento, com fixtures sintéticas explicitamente de teste e sem alegar dados reais de drift. PSI >0,20 sozinho não recomenda retreino; exige também declaração de avaliação independente com labels reais. O modelo integrado foi avaliado em holdout estratificado de 8.671 registros: acurácia 0,9407, precisão PHA 0,45, recall PHA 0,0176, F1 PHA 0,0338 e ROC AUC 0,8508. Esses números pertencem ao modelo reconstruído nesta entrega, não ao binário histórico do documento original.

## Pacote e dependência externa

O empacotador `python3 scripts/package_delivery.py` inclui fonte, build, snapshot, raw de auditoria, manifesto, documentação, testes, capturas e o artefato `backend/models/pha-sbdb-reconstructed-v1.joblib` com seus metadados e hashes. Exclui `.git`, `node_modules`, `.venv`, caches, ambientes privados e logs operacionais. Acrescenta `SHA256SUMS.txt` para cada arquivo; verifica CRC e SHA-256 internos e gera checksum externo do ZIP. O resultado real é registrado em `validation/package.txt` na preparação final.

**Limitação:** o modelo é uma reconstrução treinada a partir da SBDB e não deve ser confundido com uma API de risco operacional. A baixa recuperação da classe PHA deve orientar a UX; novas versões exigem nova coleta, avaliação, hash e registro. O catálogo e o renderer continuam operacionais mesmo se a API ML for desligada.
