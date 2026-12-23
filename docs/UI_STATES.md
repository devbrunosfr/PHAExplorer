# Estados do catálogo e painel ML

## Catálogo

O modo normal usa 32 PHAs oficiais do snapshot NASA/JPL. O contador mostra a quantidade real selecionada, e a lista permite acessar cada objeto por teclado. Metadados do conjunto informam fonte, horário, regra, IDs e SHA-256. A leitura local valida o hash; sua falha usa a cópia datada embutida e avisa que o hash não foi novamente conferido em runtime. Uma lista insuficiente conserva a quantidade disponível e explica a causa, sem padding fictício.

O modo demonstrativo é explícito, separado e contém somente os cinco exemplos anteriores. Neles, o rótulo oficial e dados reais são ausentes; nenhuma inferência é enviada à API. Sol/Terra continuam selecionáveis, sem seção ML de asteroide.

## Consulta ML

`offline` apresenta “Classificação ML offline” e explica URL ausente ou configuração indisponível. `loading` mostra “Consultando classificação ML” sem esconder os dados orbitais ou travar a cena. `ineligible` apresenta motivo de dados, fonte, época, unidades ou limites inválidos; os nomes dos campos ausentes/inválidos vêm do contrato.

`success` apresenta “Saída de classificação orbital assistida por ML”, predição PHA/não PHA, score de decisão, modelo, versão, horário, limiar e fonte somente quando disponíveis. Metadados ausentes são “não disponível”. Resposta legada com somente `prediction` não ganha score, versão ou horário inventados. O rótulo oficial fica em linha separada e a divergência recebe explicação textual, sem alterar a designação oficial.

`invalid_request` inclui mensagem de HTTP 400; `rate_limited` tem título específico de limite de consultas (429); `server_error` explica erro interno (500 ou outro 5xx); `model_unavailable` explica que não há modelo (503). `network_error` informa impossibilidade de conexão; `bad_response` informa resposta incompatível. `timeout` recebe título específico de tempo limite. `cancelled` não substitui uma seleção mais recente: a orquestração cancela/invalida resultados obsoletos.

Todos os estados mantêm o aviso: “Classifica padrões do rótulo PHA; não é previsão de colisão ou de danos.” O painel usa texto e título além da cor e `aria-live="polite"`. Pausa e velocidade controlam apenas a animação, não o andamento assíncrono do painel.

## Cache e indisponibilidade

Resultados são reutilizados por ID, versão e hash do vetor por até cinco minutos; pedidos simultâneos do mesmo objeto são deduplicados. Nova versão de health ou health com modelo indisponível limpa o cache. `force` permite nova consulta; a resposta antiga não sobrescreve outro objeto selecionado. A ausência do champion é o estado real desta entrega; não existe opção de ligar um mock como modelo de produção.
