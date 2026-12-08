# Flashback do Meio-Dia — plano único (08/12/2026)

Reúne a edição de 07/12, o que se sabe da edição de 08/12 e as pendências das edições anteriores. Substitui
[2026-12-07-flashback-plano-unico.md](2026-12-07-flashback-plano-unico.md).

## Resumo

1. **As passagens são lentas e isso se confirma no código e na medição.** Faixa sem corte calculado toca até o último
   segundo, o detector atual deixa o fade-out quase inteiro no ar e a fala só começa depois que a música para.
2. **Regra que simplifica o sistema:** no ar, o programa só toca e fala o que já está pronto. Busca no YouTube, análise
   de áudio e classificação saem do horário do programa.
3. **A correção de samba e cama musical de 07/12 não estava em produção na edição de 08/12.** Está só preparada no
   repositório local.
4. **A edição de 08/12 rodou inteira**, sem falha de faixa (seção 1).
5. **Há uma decisão sua sobre o YouTube** (seção 4): a forma atual de usar o player tem risco frente aos termos.

## 1. As duas edições

### 07/12

| Medida | Valor |
| --- | --- |
| Janela | 12h04 a 13h59 |
| Faixas / falas / vinhetas | 30 / 17 / 4 execuções da mesma vinheta |
| Falhas de reprodução | Nenhuma |
| Pedidos de ouvinte confirmados | Nenhum |
| Fora do perfil | "Apesar de Você" (12h33) e "Aquele Abraço" (13h23), sambas marcados como MPB/Brasileira |
| Cama musical | Relato de samba, plausível. O título da cama não é registrado, então não dá para confirmar |
| Custo estimado dos provedores | R$ 5,32 em 2 h (conferir com as faturas) |
| Preço calculado para cliente comum | R$ 12,14 em 2 h, abaixo da proposta de R$ 22,16 (conta isenta, faturou R$ 0) |

### 08/12

- Produção rodou o commit `2e1087d` (implantado em 07/12 às 21h38). Ele traz o limite de convites e o registro de custo.
- Ficaram fora: filtro de samba/pagode e de ano, classificação das duas faixas e a cama synthwave. Os testes desses
  arquivos passam (236), mas não houve commit nem implantação.

Lida do relatório e do log em 08/12, depois do programa:

| Medida | Valor |
| --- | --- |
| Janela | 12h00 a 13h59 (início com 2 s de atraso) |
| Blocos | 54 concluídos, 1 cancelado |
| Faixas / falas / comentários | 30 (nenhuma falha, nenhuma substituta) / 19 (9,6 por hora) / 13, com 3 perguntas |
| Vinhetas distintas | 2 |
| Repetições | "depois" 6, "almoço" 4, "aumenta esse volume" 1 |
| Décadas | 1980: 17, 1990: 7, 1970: 5, outras: 1. 12 nacionais, 18 internacionais |
| Pedidos de ouvinte | Nenhum (2 chamadas sem pedido) |
| Custo estimado | US$ 1,18 (R$ 6,50): LLM 0,26 e voz 0,33 por hora; cliente comum pagaria R$ 7,41 por hora (margem 24%) |
| No log | Bloqueio anti-bot do yt-dlp, buscas no YouTube durante o ar ("Nenhuma musica encontrada"), 20 webhooks com assinatura inválida, 3 estouros de tempo do Haiku, 2 erros do filtro de conteúdo |

## 2. Erros que já tiraram qualidade do ar

| Data | O que houve | Situação hoje |
| --- | --- | --- |
| 27/11 | Créditos da Anthropic zerados; 50 min de vinhetas | Há disjuntor e log de erro. Falta aviso ao operador |
| 30/11 | Aba do painel parou; programa começou 12h57 | Aberto |
| 03/12 | Cota de busca do YouTube esgotada | Programa segue com vídeos salvos. A cota continua sendo consumida no ar |
| 04/12 | Segundo player recebeu 409 e encerrou a transmissão | Aberto: o painel ainda encerra |
| 07/12 | Samba no Flashback | Corrigido só no repositório local |

Quase todos vêm de uma dependência consultada durante o programa, sem plano B ou sem aviso.

## 3. Passagens entre música e fala

### Como funciona hoje

- O ponto de corte só existe se o áudio foi analisado. No servidor, o YouTube bloqueia a análise (anti-bot). Os cortes
  em produção foram calculados à mão em 01 e 02/12 e **vencem por volta de 01/01/2027** (cache de 30 dias). Faixa nova
  toca inteira.
- O detector só corta silêncio ou cauda com mais de 8 s abaixo de um nível forte.
- O player toca as etapas em fila: termina a música, grava o resultado no servidor, espera 150 ms, reserva o bloco no
  servidor e só então começa a fala. O fim é conferido a cada 500 ms.
- Entre duas músicas, a segunda só é carregada depois que a primeira para.
- O locutor já fala sobre a introdução, quando o início do vocal é conhecido. Sobre o final, nunca.

### Validação

**Fade-out sintético** (200 s de música, queda linear até o silêncio), no detector atual:

| Duração do fade | Quanto do fade ainda toca antes do corte |
| ---: | ---: |
| 8 s | 5 s |
| 20 s | 13 s |
| 30 s | 16 s |
| 60 s | 27 s |

**12 faixas reais**, analisadas no Mac. Números: segundos antes do fim do vídeo em que a música sai.

| Faixa | Detector atual | Ponto de passagem proposto |
| --- | ---: | ---: |
| Every Breath You Take | 7 | 22 |
| Take On Me | 6 | 18 |
| Careless Whisper | 8 | 16 |
| Menina Veneno | 5 | 16 |
| Sweet Dreams | 3 | 12 |
| Billie Jean | 6 | 11 |
| I'm Still Standing | 6 | 10 |
| Sultans of Swing | 3 | 9 |
| Listen to Your Heart | 0 | 6 |
| Stayin' Alive | 0 | 5 |
| Flor de Lis | 0 | 5 |
| Infinita Highway | 0 | 2 |
| **Média** | **3,7** | **11** |

Proposto = último instante em que o volume (média de 1 s) fica a até 9 dB do nível típico da faixa, mais 1 s.

Limites: a medida é de volume, **ninguém ouviu os pontos**; o vídeo achado pela busca pode não ser o mesmo salvo em
produção; o tempo de carregamento entre duas músicas e o das gravações no servidor não foram medidos.

### Regra nova, por tipo de final

| Final da faixa | O que fazer |
| --- | --- |
| Fade-out | Sair no ponto de passagem, com fade de 2 a 3 s |
| Final seco | Tocar até o fim e emendar sem pausa |
| Volume baixo e estável (coda de piano, voz e violão) | Não cortar: só vale cortar se o volume continua caindo |
| Solo ou instrumental longo depois do último verso | Sair 8 s depois do último verso, no fim de uma frase musical |
| Faixa com mais de 5min30 | Usar versão de rádio; sem ela, sair depois de um refrão marcado à mão |

Proteções: nunca cortar antes da última palavra cantada, nunca antes de 2 min tocados, e permitir "tocar inteira" por
faixa. O instrumental longo e a proteção do vocal exigem saber onde o canto termina (transcrição do trecho final,
estimada em cerca de US$ 5 para as 596 obras). **Essa parte não foi testada** e a rodada paga depende da sua aprovação.

### Como a passagem deve soar

- **Música → fala:** a voz, já preparada, entra no ponto de passagem sobre o final que está sumindo. Meta: até 0,3 s
  sem nada em primeiro plano.
- **Música → música:** fade curto e uma assinatura sonora de 1 a 2 s (arquivo próprio) cobrindo o carregamento. Não
  sobrepor dois players do YouTube (seção 4).
- **Fala → música:** manter a entrada atual, com a fala sobre a introdução quando couber.
- **No player:** conferir a posição a cada 100 ms, reservar o bloco seguinte antes do ponto de passagem e gravar o
  resultado do anterior sem segurar o áudio.

O relógio já calcula a duração pelo ponto de corte, então o horário final se ajusta sozinho. Com 30 faixas, a média
medida daria cerca de 3 a 4 minutos a mais de programação nas 2 h.

## 4. Decisão sua: uso do YouTube

O que os [requisitos do player](https://developers.google.com/youtube/terms/required-minimum-functionality) e as
[políticas](https://developers.google.com/youtube/terms/developer-policies) dizem, comparado ao que o sistema faz:

| Regra | O que o sistema faz |
| --- | --- |
| Não baixar nem guardar o conteúdo sem autorização (III.E.1) | A análise de cortes baixa e decodifica o áudio |
| Não ter mais de um player tocando sozinho ao mesmo tempo (RMF) | Cama e música são dois players |
| Não separar nem modificar áudio ou vídeo; não tocar em player não exibido (III.I) | Abaixa o volume e fala por cima. Aplicar a regra a isso é interpretação minha; a visibilidade dos players não foi conferida |

Isso não é parecer jurídico. A cama em arquivo próprio já elimina o segundo player. A saída completa é tocar áudio de
fonte licenciada para rádio: permite cortes, sobreposição real e acaba com cota e anti-bot. Recomendo decidir isso antes
de investir mais em mixagem sobre o YouTube.

## 5. Simplificações

| Hoje | Proposta | O que deixa de dar errado |
| --- | --- | --- |
| Dados da faixa em CSV, lista no código, lista do programa, tabela `musicas` e cache temporário | Uma ficha por faixa no banco: vídeo, duração, entrada, ponto de passagem, tipo de final, vocal, gênero, ano, conferido | Corte que vence, classificação divergente |
| Busca e análise durante o programa | Só entra no ar faixa com ficha pronta; o resto é preparado fora do horário | Cota, anti-bot, versão errada |
| Samba barrado por lista de exceção; faixa sem ficha passa | Só toca o que está conferido para o perfil. Começar pelas faixas já com vídeo e ampliar | Novo gênero indevido |
| Cama escolhida por busca a cada início; sem resultado, sem cama | Poucos arquivos próprios, registrados no relatório da edição | Samba ao fundo, pausa muda, segundo player |
| Regras do Flashback presas ao nome do perfil `flashback` | Décadas e gêneros como configuração do programa | Regra que não vale por diferença de perfil |
| Campo `intervalo_ms` e cálculo antigo de pausa ainda enviados | Remover depois de confirmar que não há painel antigo | Duas regras de pausa |
| `router.py` (3.480 linhas) e `useLiveEngine.ts` (2.439) | Extrair o player e as passagens num módulo próprio ao fazer a seção 3, sem reescrita geral | Mudança em um ponto quebrar outro |

## 6. Plano de execução

### Etapa 0 — antes da próxima edição

| Ação | Pronto quando |
| --- | --- |
| Publicar a correção de samba e cama (envio ao `master` implanta; fazer fora do ar, leva uns 23 min) | Edição sem samba e cama identificada por escuta |
| Ler a edição de 08/12 (comando abaixo) | Seção 1 completa |
| Recalcular os cortes das faixas já salvas, para não vencerem | Cache renovado |

### Etapa 1 — passagens

| Ação | Pronto quando |
| --- | --- |
| Ponto de passagem e tipo de final no detector, com testes de fade, final seco e coda baixa | Testes passam |
| Gravar o resultado no banco, calculado fora do servidor | Toda faixa em rotação tem ponto |
| Ouvir 20 passagens antes de publicar | Você aprova; ajustar os 9 dB se cortar cedo |
| Voz sobre o final, assinatura entre músicas, ordem das gravações no player | Silêncio medido no relatório: até 0,3 s antes de fala e 1,5 s entre músicas |

A versão mais nova do `yt-dlp` (2026.12.06) achou áudio de faixas que a fixada no projeto (2025.06.09) não achou, e
falhou em outras. Testar a atualização antes do cálculo em lote.

### Etapa 2 — catálogo pronto

Ficha única, cama em arquivo, só faixa conferida no ar, conferência de gênero e ano das 596 obras.
**Pronto quando** uma edição de 2 h roda sem nenhuma busca no YouTube.

### Etapa 3 — erros visíveis

| Ação | Cobre |
| --- | --- |
| Aviso no painel e no celular: bloco sem música, saldo ou cota esgotados, programa não iniciado até 12h02 | 27/11, 30/11, 03/12 |
| Painel esperar a reserva de 60 s expirar quando receber 409 | 04/12 |
| Relatório da edição com blocos sem faixa, maior silêncio, cama e ponto de passagem usados | Todas |
| Barrar na fala instrução interna e aniversário ou recado sem registro (não encontrei filtro para isso) | 03/12 |

## 7. O que foi feito em 08/12 (branch `feat/passagens-flashback`, ainda não publicado)

| Item | Situação |
| --- | --- |
| Samba, pagode e cama synthwave de 07/12 | Em commit |
| Ponto de passagem e tipo de final no detector | Feito, com testes |
| Ficha de áudio no banco, calculada fora do servidor | Feito. 264 dos 284 vídeos analisados ([fichas](2026-12-08-fichas-audio.jsonl)); 20 sem análise. **Ainda não gravadas em produção** |
| Voz sobre o fade, assinatura entre músicas, posição a cada 100 ms, avisos ao servidor sem segurar o áudio | Feito, com testes. Só atua em faixa com ficha de fade |
| Cama em arquivo próprio | Feito. Liga ao escrever `arquivo:synthwave` na música de fundo do programa |
| 409 de outro player e preparo vencido | O painel espera a vez ou gera outro bloco |
| Relatório: blocos sem faixa, silêncios, cama, tipo de final | Feito |
| Avisos ao administrador (notificação e e-mail) | Feito: não começou, cota, IA ou voz sem saldo, bloco sem música. Um por problema por dia |
| Instrução interna e aniversário ou recado sem registro | Filtrados antes da voz |

Não feito:

- **Solo longo depois do último verso e faixa com mais de 5min30:** dependem da transcrição paga. Dá para marcar à mão
  na ficha.
- **"Tocar só o que está conferido" e conferência de gênero e ano das 596 obras:** dependem de revisão humana.
- **Reservar o bloco seguinte antes do ponto de passagem:** o servidor daria o bloco anterior como interrompido. A
  reserva acontece na troca; num fade o final cobre esse tempo, num final seco o silêncio aparece no relatório.
- **Nada foi ouvido:** passagens, assinatura e cama são só medidos. A meta de silêncio se confere na primeira edição.

## Depende de você

- Ouvir as [20 passagens](2026-12-08-passagens-para-ouvir.md) antes de publicar.
- Autorizar o envio ao `master` (implanta em produção) e, depois, a gravação das fichas no banco de produção:
  `ssh ubuntu@40.160.150.84 "cd /opt/locufy && docker compose exec -T backend python -m app.live.importar_fichas --conferir" < docs/analises/2026-12-08-fichas-audio.jsonl`
  (conferência; sem `--conferir` grava).
- Decidir sobre o YouTube (seção 4).
- Aprovar a rodada paga de transcrição do final das faixas.
- Ouvir: passagens, vinhetas 18 a 22 (ainda desativadas na última verificação, em 02/12) e fala v4 × Turbo.
- Conferir na fatura o preço da voz antes de mexer na tarifa.
