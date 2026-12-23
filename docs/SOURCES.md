# Fontes verificadas na adaptação

A documentação [SBDB Query API](https://ssd-api.jpl.nasa.gov/doc/sbdb_query.html), consultada em 26/11/2026, define o endpoint `https://ssd-api.jpl.nasa.gov/sbdb_query.api`, versão1.0, campos `spkid/full_name/pdes/kind/neo/pha/epoch/equinox/e/a/i/om/w/ma/q/per/diameter/H/moid`, paginação por `limit` e `limit-from`, ordenação por `spkid` e precisão por `full-prec=true`. `epoch` é dia juliano TDB; a/q em UA, i/om/w/ma em graus e per em dias. O SPK ID é estável; o ID interno não é utilizado.

A documentação [SBDB Filter Parameters](https://ssd-api.jpl.nasa.gov/doc/sbdb_filter.html) confirma `sb-kind=a` e `sb-group=pha`. Não existem no contrato consultado os parâmetros presumidos `sb-pha` ou `sb-neo`; eles não são usados. O cliente valida adicionalmente `kind in an/au`, `neo=Y` e `pha=Y`.

A definição oficial [CNEOS PHA](https://cneos.jpl.nasa.gov/glossary/PHA.html) usa MOID≤0,05UA e magnitude absoluta H≤22,0. Esta entrega preserva o rótulo publicado pela fonte. MOID e H são metadados de auditoria, não features do modelo. PHA não significa colisão prevista; a classificação ML é uma camada experimental distinta.

A aquisição ocorre pelo script Python no servidor, sequencialmente, com retentativas limitadas e preservação das respostas originais. O navegador lê apenas um snapshot local verificado de32 registros e seu manifesto, sem consultar o catálogo completo ou JPL por AJAX. Uma coleta real foi executada; o resultado é um snapshot datado e não uma integração contínua de produção.

O modelo integrado foi treinado neste projeto com 43.353 registros válidos da SBDB (2.559 PHA e 40.794 não PHA). No holdout estratificado de 8.671 registros, obteve acurácia 0,9407, precisão PHA 0,4500, recall PHA 0,0176, F1 PHA 0,0338 e ROC AUC 0,8508. Essas métricas são do modelo desta entrega e não devem ser atribuídas a outro relatório.
