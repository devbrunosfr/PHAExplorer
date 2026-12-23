# Decisões de adaptação

## Modelo SBDB integrado

O PDF descreve um Gradient Boosting Hist v2, mas não inclui pesos, código original, hash ou URL de inferência. O endereço recebido é documentação SBDB. A entrega fornece integração e API executável, mas não inventa um champion, não treina um substituto e não publica métricas não reproduzidas. `registry.json` mantém v1/v2/champion indisponíveis. Mocks ficam exclusivamente nos testes, identificados como `test-only`.

## Fonte e seleção

Foi usada SBDB Query com `sb-kind=a` e `sb-group=pha`, campos documentados, precisão completa e paginação sequencial. Não foram usados parâmetros presumidos `sb-pha`/`sb-neo`. Além do filtro remoto, validam-se `kind`, NEA/PHA oficiais, fonte, oito números, unidades e época. SPK IDs são normalizados e ordenados numericamente. A regra fixa `first_32_eligible_sorted_by_spkid` não implica perigo, representatividade estatística ou distância. Os 2.522 registros fora do limite são descartes de seleção, não dados inválidos.

A SBDB pode mudar entre páginas. Foram congeladas as três respostas originais, URLs, horários e hashes para reprodução exata do lote entregue. Uma coleta futura poderá mudar IDs/dados/hash e precisa de novo build. Não foi criado monitoramento ou coleta contínua de produção.

## Snapshot e integridade

O hash SHA-256 está no manifesto separado para evitar um hash autorreferente do próprio JSON. O snapshot contém os 32 objetos e o manifesto lista seus IDs e todos os descartes. A cópia servida é conferida por WebCrypto antes de uso. Se a leitura falhar, usa-se a cópia embutida validada na entrega; a UI informa o fallback e não afirma que seu hash foi novamente verificado em runtime. Hash garante integridade dos bytes, não assinatura digital ou confiança automática em um manifesto de origem não confiável.

## Real, demonstrativo e artístico

O modo principal contém somente PHAs reais; o modo demonstrativo preserva os cinco exemplos anteriores, explicitamente separado. Nunca se completa uma lista real insuficiente com fictícios. Identidade e elementos de objetos reais são NASA/JPL, mas mesh, textura, cor, marcador e tamanho visual são artísticos. Ausências físicas são `null` e “não disponível”.

## Órbitas e tempo

Foi escolhida a política recomendada do PDF: propagação Kepleriana de dois corpos a partir de época TDB, anomalia média e período. A data do relógio UTC vira um dia juliano aproximado; não há conversão TDB/UTC precisa, perturbações ou solução de efemérides oficial. A referência de propagação é visível e a velocidade é didática. Não se apresenta posição como observação atual operacional. Não se derivam features de geometria ou fase de exemplos demonstrativos para alimentar ML.

## Contrato e saída ML

A API aceita somente oito features canônicas, sem H/MOID, em unidades fixas e com tolerâncias documentadas para q e período. Os limites adicionais de órbita elíptica atendem o catálogo NEA selecionado; não são um classificador geral de cometas ou órbitas hiperbólicas.

O contrato binário é `0=não PHA` e `1=PHA`. Artefatos com strings, booleanos, multiclasses ou codificação desconhecida são rejeitados; não há mapeamento adivinhado. Nome/versão/escopo vêm dos metadados do operador. A compatibilidade e qualidade do champion real continuam não verificadas até recebê-lo. O frontend aceita resposta legada com somente `prediction`, sem inventar score, versão ou horário. `label` numérico da API permanece um alias compatível; a UI apresenta texto a partir da codificação explícita.

Score é somente a probabilidade genuína da classe prevista, quando `predict_proba`/`classes_` permitem mapear; caso contrário é nulo. Threshold é metadado, não altera a saída nem o score. Oficial NASA/JPL e predição ML ficam separados, incluindo mensagem de divergência.

## Rede, cache e implantação

Inferência é sob demanda na seleção, nunca no loop 3D. Cliques repetidos são deduplicados; troca de seleção cancela/invalida respostas antigas. O cache dura cinco minutos, com chave ID + versão + hash do vetor; health com nova versão ou modelo indisponível o limpa. Pausa afeta animação, não a promessa de inferência.

Frontend estático é o padrão, sem URL ML. Flask é executado separadamente. O proxy `/api/ml` existe somente no Vite de desenvolvimento; produção precisa de URL HTTPS configurada ou proxy de infraestrutura. Esta entrega não publica uma API real nem promove o checkpoint a site publicado automaticamente.

## Limites de segurança e MLOps

Artefatos são controlados por operador e verificados por pin externo antes de desserializar; pickle/joblib continua executável e não deve receber uploads. CORS é uma política de navegador, não autenticação. Rate limit é por conexão/IP e por processo, sem confiança implícita em forwarded headers. Deadline limita resposta, não interrompe à força o modelo em thread; isolamento rígido e rate limit distribuído exigem infraestrutura adicional.

Métricas de serviço incluem p50/p95/p99, erros inesperados e 5xx. Os alvos são erros inesperados ≤1%, p95 ≤500 ms e zero 5xx. Um 503 por artefato inválido viola o alvo zero 5xx. Resultados do holdout do modelo SBDB são separados de testes com mocks e não representam desempenho operacional futuro. PSI >0,20 indica drift; retreino exige também queda confirmada com labels reais. Não há falsa acurácia de produção.
