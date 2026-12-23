# Contrato da API — classificador educacional de rótulo PHA

**Estado do modelo:** o artefato `sbdb-reconstructed-v1` está incluído, com hash, metadados e métricas de holdout. Ele foi treinado a partir dos rótulos oficiais da NASA/JPL SBDB e é o classificador desta entrega; não é uma previsão de impacto nem um rótulo oficial.

**Finalidade:** classificação educacional de um rótulo oficial de objeto PHA. Não é previsão de colisão, probabilidade de impacto/dano, aconselhamento de segurança, fonte astronômica oficial ou decisão automatizada de risco. `is_official_label` é sempre `false`.

## Configuração e carregamento

`create_app(config=None)` lê config de Flask e, por padrão, as variáveis `MODEL_PATH`, `MODEL_METADATA_PATH`, `MODEL_SHA256`, `MODEL_METADATA_SHA256`, `ALLOWED_ORIGINS`, `RATE_LIMIT_*`, `INFERENCE_*`, `JSONL_LOG_PATH` e `TEST_TYPE`. Com o artefato padrão e seus pins válidos, a app inicia com o modelo carregado. Se os arquivos ou pins forem removidos ou incompatíveis, a app inicia em estado degradado.

Antes de desserializar, o loader exige pins externos válidos de 64 hex para `MODEL_SHA256` e `MODEL_METADATA_SHA256`, verifica ambos sobre os bytes exatos dos arquivos e exige que `metadata.sha256` corresponda ao pin do artefato. Verifica ainda versão exata de scikit-learn, ordem exata das features, `model_version`, `model_name` e `scope=classification_of_official_pha_label`. Só depois chama `joblib.load`; o objeto precisa expor `predict` e pode opcionalmente expor `predict_proba`.

Metadados mínimos:

```json
{
  "sha256": "<SHA-256 do artefato, igual ao pin externo>",
  "sklearn_version": "<versão exata do runtime>",
  "feature_order": ["e", "a", "i", "om", "w", "ma", "q", "per"],
  "model_version": "<versão do artefato declarada pelo operador>",
  "model_name": "<nome do artefato declarado pelo operador>",
  "scope": "classification_of_official_pha_label",
  "threshold": 0.5
}
```

`threshold` pode ser omitido/null ou um número finito em `[0,1]`. O artefato `sbdb-reconstructed-v1` declara `0.5` como limiar informativo de probabilidade de PHA (acima de 0,5 o estimador retorna PHA); ele não é aplicado para alterar a saída nem o score. `backend/registry.json` lista v1, v2 e champion como indisponíveis, com hashes `null`; não inventa artefatos nem checksums.

**Confiança:** `joblib`/pickle é executável durante a desserialização. Artefatos e JSONs devem vir somente de operador confiável, em paths protegidos e imutáveis para usuários da API, com hashes obtidos fora de banda. Não existe endpoint de upload.

Após desserializar bytes confiáveis, o loader exige `classes_` com exatamente as classes numéricas `0=não PHA` e `1=PHA`, sem booleanos ou strings. Não se adivinha o mapeamento de outra codificação. A saída de cada inferência também é validada e convertida para inteiro 0/1; uma classe incompatível produz erro JSON 500, nunca sucesso que o frontend não possa interpretar. A compatibilidade do artefato desta entrega é verificada antes da desserialização por hash, versão, features, escopo e classes.

## `GET /health`

Público e sem autenticação.

Sem artefato válido:

```http
HTTP/1.1 200 OK
Content-Type: application/json
```

```json
{"status":"degraded","model_loaded":false,"available":false,"model_available":false,"model_version":null}
```

Com artefato válido, retorna `200`, `status: "ok"`, `model_loaded: true`, `available: true`, `model_available: true` e a versão declarada em `model_version`. Sem artefato, a versão é `null` (não se presume v1/v2). Health não afirma acurácia nem disponibilidade de fontes externas.

CORS permanece restrito: origin autorizado recebe `Access-Control-Allow-Origin` exato; origin não permitido não recebe permissão CORS, mas um GET de health continua `200`.

## `POST /predict`

Content-Type requerido: `application/json`. Corpo máximo: **16 KiB**. Forma exata, sem chaves adicionais na raiz ou em `features`:

```json
{
  "features": {
    "e": 0.1,
    "a": 1.0,
    "i": 10.0,
    "om": 20.0,
    "w": 30.0,
    "ma": 40.0,
    "q": 0.9,
    "per": 365.2568983
  }
}
```

As oito entradas devem ser números JSON reais inteiros/decimais finitos; strings numéricas, booleanos, `null`, `NaN` e `Infinity` são rejeitados. A ordem contratual é `e,a,i,om,w,ma,q,per`.

| Campo | Regra |
|---|---|
| `e` | `0 <= e < 1` |
| `a` | `0 < a <= 100` |
| `i` | `0 <= i <= 180` |
| `om`, `w`, `ma` | `0 <= valor <= 360` |
| `q` | `q > 0` e `abs(q - a*(1-e)) <= max(1e-6, a*0.005)` |
| `per` | `0 < per <= 1e7` e `abs(per - 365.2568983*a**1.5) <= 2% do período calculado` |

### Sucesso `200`

```json
{
  "request_id": "<UUID gerado pelo servidor>",
  "model_version": "<metadado do modelo carregado>",
  "model_name": "<metadado do modelo carregado>",
  "prediction": 1,
  "label": 1,
  "score": 0.75,
  "threshold": 0.5,
  "is_official_label": false,
  "scope": "classification_of_official_pha_label",
  "features_used": ["e", "a", "i", "om", "w", "ma", "q", "per"],
  "inference_timestamp": "<UTC ISO-8601>",
  "warning": "Educational classifier output only: this is not an official PHA label, collision prediction, or damage assessment. The warning is informational and does not modify the score."
}
```

`prediction`/`label` refletem a classe devolvida pelo estimador, não uma classe oficial ratificada. `score` é a probabilidade **real** de `predict_proba` para a classe prevista, mapeada por `classes_`; é `null` se não existir, falhar ou não puder ser mapeada. Não se sintetiza score a partir de `predict`, da classe ou do threshold. `threshold` é apenas o metadado configurado; não é aplicado para alterar resultado ou score. `features_used` contém nomes, nunca valores.

### Respostas de erro

Todos os erros são JSON, sem corpo orbital ou traceback, no formato:

```json
{"error":{"code":"<código estável>","message":"<mensagem segura>"},"request_id":"<UUID>"}
```

`fields` pode acompanhar validação e lista apenas nomes de campos. O header `X-Request-ID` repete o identificador gerado pelo servidor.

| HTTP | Código típico | Condição |
|---:|---|---|
| `400` | `invalid_json`, `invalid_content_type`, `invalid_payload` | JSON incorreto, tipo de mídia incorreto, campos/tipos/limites/relações inválidos |
| `403` | `origin_forbidden` | Origin não autorizado em `/predict` ou preflight |
| `413` | `payload_too_large` | Corpo acima de 16 KiB |
| `429` | `rate_limited` | Limite por IP excedido; inclui `Retry-After` configurável em segundos |
| `500` | `internal_error` | Falha inesperada de inferência/servidor; não inclui detalhes |
| `503` | `model_unavailable` | Nenhum artefato verificado carregado |
| `504` | `inference_deadline_exceeded` | Slot ou inferência não concluídos no deadline |

## CORS, origem e limitação

`ALLOWED_ORIGINS` é lista explícita (string separada por vírgula também aceita); padrão `http://localhost:3000`. Wildcard `*` é rejeitado. Não se habilita credencial CORS. Requests sem `Origin` e requests cuja origem corresponda ao scheme/host efetivo da própria API são permitidos. Origin cross-origin não autorizado é negado em `/predict` e em qualquer preflight; health continua público mas sem cabeçalho de autorização CORS.

O limitador usa endereço de conexão `REMOTE_ADDR`, janela deslizante, estado em memória por processo e `Retry-After` configurável. Headers `X-Forwarded-For` não são confiados. Em deployments com proxy ou vários workers, rate limit global/trust de IP exige configuração explícita e segura no proxy/infraestrutura.

Inferência ocorre em executor com concorrência limitada por worker. `INFERENCE_TIMEOUT_SECONDS` limita espera de slot e resposta; a chamada Python de modelo que já bloqueou não pode ser terminada com segurança. Seu slot fica ocupado até completar, impedindo concorrência acima do limite. Deadline não garante interrupção de código malicioso ou não cooperativo; use isolamento de processo se requerido.

## Assistente conversacional (`/api/assistant`)

`GET /api/assistant/health` é público e não sonda o Ollama: retorna `status` (`fallback`), `ollama_configured` (booleano; `false` significa modo somente regras, sem modelo), `ollama_reachable` e `model_available` (`null` = não verificado) e `database_ready`. `POST /api/assistant/chat` recebe `{message, conversation_id?, history?}` (mensagem de 1 a 4000 caracteres, histórico de até 10 mensagens com papéis `user`/`assistant`).

O histórico enviado pelo navegador é informação não confiável: o servidor mantém o histórico da conversa por instância e nunca repassa ao modelo falas do assistente fornecidas pelo cliente. A pergunta atual não é duplicada no histórico. O contexto do modelo é limitado (resposta base, até dois documentos resumidos e até dois registros), e a redação do modelo é descartada se qualquer número mudar em relação à resposta calculada pelo código.

A origem é validada por allowlist explícita mais a própria origem (`ALLOWED_ORIGINS`, padrão `http://localhost:3000`); origem não autorizada recebe `403 origin_forbidden`. O limite por IP é uma janela deslizante em memória (`ASSISTANT_RATE_LIMIT_REQUESTS`, padrão 30; `RATE_LIMIT_WINDOW_SECONDS`, padrão 60) e devolve `429 rate_limited` com `Retry-After`. Isso vale no Flask e na função Vercel `api/assistant/chat.py`; em serverless o limite é por instância, e o firewall/WAF da Vercel deve ser usado para um limite compartilhado.

## Logs e operação MLOps

Uma linha JSONL por chamada `/predict` registra apenas campos gerados/confiáveis pelo serviço: `request_id`, `status`, `latency_ms`, `version`, `test_type`, `error_unexpected`. Não registra IP, features, valores orbitais, classe prevista, corpo ou texto de exceção. `JSONL_LOG_PATH` configura arquivo; sem caminho, escreve em stdout para coleta pela plataforma. Retenção/rotação é responsabilidade operacional.

Métricas locais:

```bash
.venv/bin/python -m backend.metrics_cli /caminho/api.jsonl
.venv/bin/python -m backend.psi_cli --baseline baseline.csv --current current.csv
```

`metrics_cli` calcula p50/p95/p99, taxa `error_unexpected`, total 5xx e sinaliza os alvos `error_unexpected <= 1%`, `p95 <= 500 ms` e `http_5xx_count = 0`. Um 503 por artefato removido ou inválido viola o alvo zero 5xx e deve ser tratado operacionalmente. É observabilidade de serviço, não qualidade do modelo.

`psi_cli` usa CSV baseline/current com cabeçalho exatamente nas oito features e bins fixados pelos quantis do baseline. Marca drift somente para `PSI > 0.20`. PSI sozinho nunca recomenda retreino. A recomendação vira `true` apenas se pelo menos uma feature superar 0,20 **e** o operador fornecer `--labels-confirmed-performance-decline`, atestando avaliação independente com ground truth e degradação confirmada. A CLI não verifica essa avaliação nem calcula acurácia. Não se reporta acurácia de produção sem ground-truth labels representativos.

## Publicação online (Vercel Functions)

O frontend publicado em `https://pha-explorer.vercel.app` configura `VITE_ML_API_URL=/api/ml` via `.env.production` e consulta a mesma origem. As Vercel Functions `api/ml/health.py` e `api/ml/predict.py` expõem `/api/ml/health` e `/api/ml/predict` usando `backend/ml_serverless_runtime.py`, que executa em Python puro as árvores exportadas do artefato verificado (`backend/serverless/pha-sbdb-reconstructed-v1.trees.json`, SHA-256 fixado no runtime). O contrato de entrada/saída, validação, limite de 16 KiB, CORS e formato de erros é o mesmo descrito acima; o modelo exportado é comparado ao `joblib` por `scripts/verify_serverless_ml.py` e não depende de scikit-learn em produção.

## Instalação e execução

Dependências fixadas para Python 3.11/3.12 em `backend/requirements.txt`; testes: `python -m pytest backend/tests -q`. Para executar manualmente após instalar e configurar o artefato:

```bash
.venv/bin/gunicorn --bind 127.0.0.1:5001 'backend.app:create_app()'
```

A API não precisa estar residente para o frontend funcionar; frontend/deploy fica sob responsabilidade da integração da aplicação.
