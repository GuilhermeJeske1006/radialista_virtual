# Execução do plano do Flashback do Meio-Dia — 02/12/2026

Plano: [plano-execucao-flashback.md](../plano-execucao-flashback.md). Implantação e mudanças em produção no fim
deste documento.

## Conferência do plano contra o código

| Ponto | O que o código fazia |
| --- | --- |
| Faixa preparada | Entrava no histórico e na rotação no preparo, mesmo que o bloco fosse descartado. |
| Retorno do player | Um fim de faixa que chegasse antes de a faixa seguinte começar a encerrava. |
| Retorno atrasado no as-run | Sobrescrevia o resultado já registrado. |
| Agradecimento sem pedido | "Obrigado a quem mandou recado" passava pelo validador. |
| Anos por extenso | 1988 saía como "mil **e** novecentos e oitenta e oito". |
| Consumo de voz | A síntese por streaming não gravava `tts_consumo`. |
| Cadência | A simulação sem relógio reproduz a edição: 20 a 22 entradas por hora. |

## Estado por item

| Item | Estado | O que falta |
| --- | --- | --- |
| 1. Execução real do player | Feito: tentativas por faixa, substitutas, anúncio divergente, retorno tardio, cancelamento e liberação de reserva. Edição = `blocos_reproduzidos.ocorrencia` (programa e dia). | Ensaiar no navegador com o YouTube real. Duas transmissões no mesmo dia dividem a mesma edição. |
| 2. Catálogo antes do ar | Parcial: `python -m app.live.validar_catalogo`. O repertório de reserva não tem obra duplicada por grafia. | Rodar em produção, resolver o que faltar e carregar as faixas no player antes da estreia. |
| 3. Histórico confirmado nas falas | Feito: o histórico diz o que foi anunciado e não tocou, o texto pede transição neutra e o preparo é descartado. | A falha só é conhecida na hora de tocar; não há troca antes da fala. |
| 4. Participação com pedido real | Feito: agradecimento sem pedido associado é removido antes da voz. | Observar no piloto. A remoção pode custar uma reescrita. |
| 5. Números antes da voz | Feito: anos, horas, temperatura e frequência. | Ouvir a pronúncia; cadastrar "U2" no glossário se a voz errar. Datas sem fonte continuam fora da fala. |
| 6. Relógio piloto | Aplicado no programa 3; testado em simulação. | Ouvir a primeira edição. |
| 7. Classificação e mistura | Parcial: década, gênero e origem em `backend/app/live/dados/classificacao_repertorio.csv`; a mistura desempata entre obras igualmente descansadas. | Conferir os anos, completar os 25 em branco e preencher energia e papel por escuta. |
| 8. Variação e vinhetas | Parcial: limite de 2 por hora para as expressões saturadas. | Produzir as seis vinhetas e ouvir a edição. |
| 9. Custo por edição | Feito: consumo atribuído a conta e programa, pendências por timeout, custo do provedor separado do preço, conta isenta visível. | Confirmar o preço do v4 na fatura. |
| 10. v4 × v4 Turbo | Amostras geradas com a voz do programa. | Escuta cega. |

## Simulação de duas horas

Catálogo e rádio fictícios, voz e LLM dublês, com uma vinheta de passagem gravada, como o programa em produção. Mede a
mecânica, não a qualidade do texto ou do som. Três sementes no piloto.

| Medida | Sem relógio (configuração atual) | Relógio piloto |
| --- | --- | --- |
| Falas do locutor por hora | 20 a 22 | 8 a 10 |
| Faixas em 2 h | 25 | 27 |
| Hard times perdidos | 0 | 0 |
| Fim da última fala antes das 14h | 53 a 138 s | 3 a 8 s |

A base sem relógio foi medida sem a vinheta de passagem. Identificações saem como vinheta e se alternam entre as
ativas. O relógio piloto não tem janelas comerciais: com patrocinador, é preciso acrescentar eventos `intervalo`.

Os testes automáticos cobrem também voz mais lenta e mais rápida que a estimada e uma em cada cinco faixas
indisponível: em nenhum caso houve hard time perdido ou estouro do fim.

## Classificação do repertório

596 obras: 129 dos anos 70, 301 dos 80, 139 dos 90, 2 anteriores e 25 sem ano. Nacionais: 200 (34%), logo abaixo da
meta de 35% a 40%; para atingi-la de forma estável é preciso acrescentar repertório nacional.

Os anos vêm do catálogo público do iTunes, que erra datas (há casos de 1966 para músicas dos anos 80). As datas fora
do recorte foram refeitas ou apagadas, mas erros dentro dele podem ter ficado. A coluna `conferido` está vazia.

## Preço da voz

A página de preços da ElevenLabs consultada em 02/12/2026 mostra US$ 0,08 por mil caracteres no v4 e US$ 0,04 no v4
Turbo ([preços da API](https://elevenlabs.io/pricing/api)). O código usa 0,10 e 0,05 como base do preço ao cliente.
Essa base **não foi alterada**: o plano pede a confirmação na fatura. O relatório de custo já usa 0,08 como custo.

O cabeçalho `character-cost` da ElevenLabs não é a quantidade de caracteres: na comparação de voz veio cerca de 0,44
vez os caracteres no v4 e 0,22 no v4 Turbo. O ledger o usava como caracteres, o que cobraria menos da metade da voz.
**Corrigido em 02/12/2026**: o ledger passa a contar os caracteres enviados, a unidade da tarifa publicada. Em produção
não havia nenhum uso de voz registrado nem fatura (a única conta é isenta), então não há o que ajustar para trás.
Falta conferir na fatura se a ElevenLabs conta as marcações de direção (por exemplo `[excited]`) como caracteres.

## Linhas de base de simulação regravadas

As gravações F5 e F6 mudaram por um único motivo: o dublê encerrava com "Obrigado a quem mandou recado e a quem só
ouviu" em programas sem recado, e a regra do item 4 agora remove a frase. Com a regra desligada, as gravações antigas
passavam sem diferença.

## Aplicado em produção em 02/12/2026

- Código implantado (commits até o ajuste do relatório).
- Relógio piloto no programa 3. Backup da configuração anterior:
  `config_backups/1/musical-3-20261202T202306.json`.
- 109 pontos de corte calculados fora do servidor e carregados no cache (30 dias); 14 vídeos sem análise.
- Cinco vinhetas de passagem novas (ids 18 a 22), **desativadas** até a escuta.
- Catálogo: 63 obras com vídeo resolvido, sem divergência de identidade ou versão; 533 ainda sem vídeo (são
  resolvidas na primeira vez que tocam, uma busca cada).
- Ensaio no painel, fora do horário, com YouTube real: tentativas de faixa registradas, pausa cancelou os dois blocos
  preparados e devolveu a faixa ao repertório, consumo atribuído ao programa. Falha de vídeo e substituta só foram
  exercitadas em teste automático.

## Comparação v4 × v4 Turbo

Cinco peças com a voz do programa, em `docs/benchmarks/2026-12-02-flashback-turbo/`. Ouça antes de abrir
`gabarito.json` ou `resultados.json`. Medianas: primeiro byte 0,88 s (v4) e 0,45 s (Turbo); total 3,4 s e 3,1 s.

## Próximos passos

1. Ouvir as dez amostras às cegas e as cinco vinhetas; ativar as aprovadas em Vinhetagem.
2. Conferir na fatura da ElevenLabs o preço do v4 e como os créditos viram cobrança.
3. Ouvir a edição de 03/12 e depois rodar `relatorio_edicao` e `custo_log.py`
   ([comandos](../flashback.md#piloto-do-plano-de-02122026)).
4. Se piorar, restaurar o backup do relógio antes da edição seguinte.
