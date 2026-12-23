# Backend — PHA & Explorer

API Flask para um classificador educacional de **rótulos PHA oficiais**. O projeto inclui o modelo `sbdb-reconstructed-v1`, treinado pelo script `scripts/train_sbdb_model.py` com dados oficiais da NASA/JPL SBDB, além dos metadados, hashes e métricas do holdout. `/health` responde `200` com `status: ok` quando o artefato padrão está íntegro; `/predict` executa inferência real. Se o operador remover ou adulterar o artefato, a API entra em `degraded` e retorna `503 model_unavailable` até a configuração ser corrigida.

## Instalação e testes

Na raiz do projeto, com Python 3.11 ou 3.12:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python -m pytest backend/tests -q
```

Os testes usam estimadores temporários exclusivamente para cobrir contratos, erros, timeout e carregamento seguro. O artefato distribuído em `backend/models/` é o modelo real usado pela configuração padrão.

## Configuração do artefato confiável

Copie `backend/.env.example` para um arquivo local de ambiente somente se precisar trocar o padrão. Os pins distribuídos apontam para `backend/models/pha-sbdb-reconstructed-v1.joblib` e seu metadata. O loader calcula ambos sobre os bytes, exige que o JSON declare o hash do artefato, valida a versão exata de scikit-learn, `feature_order`, `model_version`, `model_name` e `scope`, e só então chama `joblib.load`.

**Segurança:** `joblib`/pickle pode executar código durante a desserialização. Nunca aceite artefatos de usuário, uploads, URLs ou diretórios graváveis por usuários não confiáveis. `MODEL_PATH` e `MODEL_METADATA_PATH` devem apontar para arquivos controlados pelo operador, com permissões de leitura restritas e hashes provisionados fora de banda. Alterar metadados ou artefato exige atualizar conscientemente os pins.

Formato esperado de metadados:

```json
{
  "sha256": "<SHA-256 de 64 hex do artefato, igual ao MODEL_SHA256>",
  "sklearn_version": "<versão exata instalada>",
  "feature_order": ["e", "a", "i", "om", "w", "ma", "q", "per"],
  "model_version": "<versão declarada pelo operador>",
  "model_name": "<nome declarado pelo operador>",
  "scope": "classification_of_official_pha_label",
  "threshold": 0.5
}
```

`threshold` é opcional ou `null`; se presente, deve ser um número finito em `[0,1]`. O artefato `sbdb-reconstructed-v1` usa `0.5` como limiar informativo de probabilidade de PHA (acima de 0,5 o estimador retorna PHA); ele não altera a saída nem o score. O escopo não atesta que o artefato seja oficial: a API sempre retorna `is_official_label: false`.

O estimador carregado declara `classes_` numéricas exatamente 0 e 1, com `0=não PHA` e `1=PHA`. Strings, booleanos e codificações desconhecidas são rejeitadas; cada predição também é validada. O holdout e as limitações do modelo estão registrados no metadata e no README. Alinhe o runtime à versão de scikit-learn registrada, sem editar metadados para fingir compatibilidade.

## Execução

O app factory para produção/deploy é `backend.app:create_app()`. Exemplo local — **o processo não é iniciado por este README**:

```bash
.venv/bin/gunicorn --bind 127.0.0.1:5001 'backend.app:create_app()'
```

Por padrão, somente `http://localhost:3000` está na lista CORS. Configure `ALLOWED_ORIGINS` como lista explícita separada por vírgula, sem `*`. Requests sem `Origin` e requests cuja origem corresponda ao scheme/host efetivo da própria API são aceitos. Um `Origin` cross-origin não autorizado recebe `403` em `/predict` e preflight; `/health` continua público, mas nunca concede CORS a origem não autorizada.

O limite do corpo HTTP é 16 KiB. O limitador é por IP de conexão (`REMOTE_ADDR`), em memória e por processo; `X-Forwarded-For` é ignorado para evitar spoofing. Ao executar atrás de proxy, configure a confiança no proxy no servidor de borda/infraestrutura e dimensione o limite por worker — este backend não confia automaticamente em headers forwarded. Sem armazenamento compartilhado, múltiplos workers terão buckets independentes.

Inferências são executadas em pool limitado por `INFERENCE_MAX_CONCURRENCY`, com deadline de `INFERENCE_TIMEOUT_SECONDS`. Python não interrompe à força uma chamada já bloqueada: após `504`, o slot permanece reservado até o worker terminar, preservando o limite de concorrência. Use um processo/isolamento externo se forem necessários limites rígidos para código de modelo não cooperativo.

## Logs e utilitários MLOps

Cada chamada a `/predict` produz uma linha JSONL com apenas `request_id` gerado pelo servidor, `status`, `latency_ms`, versão declarada do modelo (ou `null`), `test_type` da config confiável e `error_unexpected`. Nenhum valor orbital, corpo, IP, exceção ou label é registrado. Por padrão sai em stdout; `JSONL_LOG_PATH` grava em arquivo local. Garanta rotação, retenção e permissões na infraestrutura.

```bash
.venv/bin/python -m backend.metrics_cli /caminho/api.jsonl
.venv/bin/python -m backend.metrics_cli /caminho/api.jsonl --fail-on-breach
.venv/bin/python -m backend.psi_cli --baseline baseline.csv --current current.csv
```

Métricas de serviço incluem p50/p95/p99, contagem 5xx e taxa de erros inesperados. Alvos informativos: `error_unexpected <= 1%`, `p95 <= 500 ms` e zero respostas 5xx. Um 503 por artefato inválido viola o alvo zero 5xx. `--fail-on-breach` retorna código 2 se não houver dados ou algum alvo falhar. As métricas de qualidade do modelo ficam no metadata gerado pelo treinamento.

A CLI PSI requer CSVs com cabeçalho exatamente na ordem das oito features, estima bins pelos quantis do baseline, usa suavização numérica e compara a distribuição atual ao baseline; `PSI > 0.20` sinaliza drift de entrada. PSI sozinho **não** recomenda retreino: apenas `--labels-confirmed-performance-decline`, declaração do operador baseada em avaliação independente com ground truth, permite `retrain_recommended: true` se também houver PSI acima do limiar. A ferramenta não valida a veracidade dessa declaração nem calcula métricas de classificação. Não publique acurácia de produção sem labels ground truth representativas.

## Escopo educacional e não-finalidade

A classificação de rótulo PHA não é avaliação de risco de colisão, probabilidade de impacto, dano, consulta astronômica oficial ou substituto de fontes/catálogos oficiais. `score` é apenas uma probabilidade retornada de verdade por `predict_proba` para a classe prevista; é `null` se o modelo não retornar uma probabilidade mapeável. O campo `warning` é informativo e não altera o score.
