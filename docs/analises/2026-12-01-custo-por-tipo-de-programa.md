# Custo por tipo de programa e preço do site (01/12/2026)

Pedido: atualizar o site e as telas com o preço real do novo locutor (plano único: Claude Sonnet 5.5 + ElevenLabs v4) e validar o preço
com texto gerado de verdade, considerando que há programas com muito mais fala que outros.

## 1. Método

Simulação de 1 h de programa (`scripts/simular_hora.py --modo llm`, texto real do Sonnet 5.5, prompt completo de produção, TTS estimado
pelos caracteres do texto) em quatro perfis. O uso de tokens veio das linhas `llm_consumo` do próprio cliente de LLM. Sem cache de prompt
(pior caso). Voz a US$ 0,10 por mil caracteres, classificações auxiliares (Haiku 4.5) pela premissa de 3 por geração, câmbio R$ 5,50 e
acréscimo de 100 % (cobrado = 2 × custo). Catálogo de músicas das fixtures é fictício; o tamanho do prompt é o da produção.

| Tipo de programa (fixture) | Fala/h | Gerações/h | Entrada média | Saída média | Caracteres de voz/h |
|---|---:|---:|---:|---:|---:|
| Musical enxuto (`musical_adulto` com relógio A) | 1,7 min | 11 | 7.608 | 109 | 1.316 |
| Popular e regional (`popular_sertanejo`) | 4,7 min | 14 | 7.267 | 186 | 3.524 |
| Musical com locutor (`musical_curado`, sem relógio, como o programa 3) | 6,5 min | 23 | 9.256 | 117 | 5.087 |
| Variedades e conversa (`variedades_leves`) | 18,8 min | 27 | 8.330 | 324 | 14.501 |

## 2. Preço por hora de programa no ar

| Tipo | Texto | Classif. | Voz | Custo/h | **Cobrado/h (2×)** | US$/h |
|---|---:|---:|---:|---:|---:|---:|
| Musical enxuto | 1,97 | 0,24 | 1,45 | R$ 1,83 | **R$ 3,66** | 0,33 |
| Popular e regional | 2,52 | 0,30 | 3,88 | R$ 3,35 | **R$ 6,71** | 0,61 |
| Musical com locutor | 4,98 | 0,50 | 5,60 | R$ 5,54 | **R$ 11,08** | 1,01 |
| Variedades e conversa | 5,91 | 0,59 | 15,95 | R$ 11,22 | **R$ 22,45** | 2,04 |

(valores em R$ cobrados por componente; a coluna Custo/h é o total cobrado dividido por 2.)

A voz é o maior componente em todos os tipos; programa de conversa custa mais de 6 vezes o musical enxuto.

## 3. Checagem com produção

Logs de hoje, 12h–14h (programa 3, plano antigo Opus + Sonnet, `scripts/custo_log.py`): **US$ 1,06/h** (LLM 0,71 + voz 0,35), 3.490 caracteres/h,
≈ 24 chamadas de texto por hora e cache de prompt lendo 50 % dos tokens de entrada (a correção de 01/12 funcionou: em 30/11 era 0 %). Sonnet
5.5 em produção custou US$ 0,014 por chamada contra US$ 0,0197 da simulação sem cache. Conclusão: a simulação é um teto conservador do plano
novo (musical com locutor ≈ US$ 1,01 sem cache; com a leitura de cache de hoje fica perto de US$ 0,85) e o volume de chamadas bate.

## 4. O que o site e o painel passaram a dizer

- Antes: "≈ R$ 8,35/h" (premissa de 6 min de fala e prompt de 1.500 tokens, em torno de 6 vezes abaixo do real) e 9 combinações de modelo.
- Agora: um locutor só e preço **por tipo de programa**, de ≈ R$ 3,66 a ≈ R$ 22,45 por hora; "a partir de" no topo; o calculador pede o tipo de
  programa em vez de combinação de modelos. Tela Assinatura passou a "Locução em uso" (sem troca de modelo), onboarding e cadastro de radialista
  mostram o plano fixo e a tabela por tipo. Textos de Ajuda, Termos e do assistente de suporte seguem o mesmo.
- Os números da landing são gerados por `backend/scripts/gerar_precos_landing.py` a partir de `app.billing.combinacoes.PERFIS`; um teste
  (`tests/test_precos_landing.py`) falha se `config.js` ou o `index.html` ficarem desatualizados.

## 5. Limites desta validação

- Sem cache de prompt: a fatura real tende a ficar abaixo; a estimativa é a de pior caso para não surpreender o cliente.
- Uma hora por perfil: a variação entre programas existe (relógio, pedidos, notícias); recalibrar `PERFIS` depois de algumas semanas de uso medido
  (`custo_log.py` com os logs de produção) e rodar o gerador.
- Áudio e imagem de ouvinte no WhatsApp (transcrição, visão) cobram à parte e não entram no valor por mensagem.
- Preço de voz da ElevenLabs a US$ 0,10 por mil caracteres é a tarifa de referência do código; confirmar na fatura.

## 6. Mensagem de WhatsApp (medida em 01/12/2026, segunda rodada)

Atendimento real (`app.whatsapp.atendimento.atender`) com LLM real, conta/rádio/programa da fixture, uma conversa de 10 mensagens de ouvinte
(saudação, pedido de música, pedido de abraço, perguntas, agradecimento), histórico crescendo como em produção, sem cache.

| Chamada | Quantas | Entrada média | Saída média | US$ cada |
|---|---:|---:|---:|---:|
| Classificação da mensagem (Haiku 4.5) | 10 em 10 mensagens | ≈ 500 | ≈ 70 | 0,00084 |
| Resposta gerada (Sonnet 5.5, prompt da persona + histórico) | 3 em 10 mensagens | ≈ 3.200 | ≈ 220 | 0,0086 |

As outras 7 mensagens foram respondidas pela própria classificação (pergunta de esclarecimento ou pedido registrado para revisão). Custo médio
da conversa: US$ 0,0034 por mensagem (≈ R$ 0,04 cobrado); pior caso, classificação + resposta gerada: US$ 0,0094 (**R$ 0,10 cobrado**). A
estimativa antiga era R$ 0,07 (1.500/150 tokens + 3 classificações). O site usa o pior caso. 

Achado no teste: o Haiku devolve o JSON da classificação dentro de ` ```json `. `interpretar` usava `json.loads` puro e cairia no fallback "Pode
explicar melhor..."; em produção o fallback não aparece em 1.440 registros, mas o parse agora usa `extrair_json` (teste em
`tests/test_whatsapp_interpretar_json.py`).
