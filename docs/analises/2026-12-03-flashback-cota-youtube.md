# Flashback do Meio-Dia — edição de 03/12/2026

Guabiruba FM, programa 3, 12h–14h. Fontes: logs do backend em produção, `blocos_reproduzidos`, `musicas` e
`relatorio_edicao`. Somente leitura; nada foi alterado em produção. A gravação não foi ouvida: a avaliação das falas é
pelo texto.

## O que aconteceu

| Horário (BRT) | Fato |
| --- | --- |
| 11:58–13:00 | Programa normal: 13 músicas. |
| 13:00:15 | YouTube responde 429: cota diária de busca esgotada. O backend pausa as buscas até 05h do dia seguinte. |
| 13:00–13:24 | Mais 5 músicas, quase todas de vídeos já salvos no catálogo. |
| 13:24–13:28 | Nenhuma faixa. 15 blocos "música" gerados só com fala (10 foram ao ar), um a cada 19 s. |
| ~13:28 | O painel parou de chamar o servidor. O bloco 317 ficou como "reproduzindo". |

## Causa

1. **A cota não cobre o programa.** Foram 97 buscas respondidas antes do 429, quase todas na primeira hora, que teve 13
   músicas: cerca de 7 por música tocada. Faixa sem vídeo salvo custa 1 busca, ou 2 quando a primeira não acha; e o
   relógio descarta candidatas que não cabem, depois de já ter gasto a busca. Na primeira hora houve 52 resoluções e
   19 falhas.
2. **A escolha insiste em faixas que não têm vídeo.** Sem cota, o programa tenta no máximo 6 obras por vez
   (`_selecionar_flashback`) e a obra que falha não entra no histórico, então volta a ser escolhida. Depois do 429
   foram 360 falhas em apenas 47 obras diferentes (uma delas 38 vezes) e 59 avisos `flashback_reserva_indisponivel`.
   Pela leitura do código, o desempate por década/origem e por duração estreita a fila a esse grupo pequeno (não
   testado isoladamente). Das 577 obras da fila do programa, 97 podem tocar sem busca (39 delas não tocam há 30 dias);
   389 nunca foram buscadas, 88 têm busca sem resultado e 3 têm vídeo recusado pelo filtro (medido após o programa).
3. **Bloco de música sem música vira fala.** Quando o relógio não acha faixa, `_resolver_musica_do_relogio` desiste
   depois de 3 alternativas ainda com `acao="musica"` (a quarta seria a vinheta). O bloco sai sem faixa, a etapa não
   avança e o ciclo se repete. O prompt pede "não prometa nada", mas o texto prometeu mesmo assim ("a próxima entrada",
   "vem aí uma sequência de clássicos").
4. **Ninguém foi avisado.** Não há alerta no painel nem notificação. O `relatorio_edicao` desta edição não aponta
   problema nenhum (`falhas_de_faixa: []`).

Efeitos colaterais:

- Falha por cota é gravada como `sem_correspondencia`: 259 das 440 obras do catálogo estão assim, boa parte
  provavelmente por isso.
- `resolver_musica_catalogada` apaga o vídeo salvo antes de buscar outro (videoclipe, versão fora do critério). Sem
  cota, a obra perde o vídeo e não ganha outro.

## Vai se repetir

A cota volta às 05h e o programa de 04/12 começa normal, mas com o mesmo consumo tende a parar de novo por volta da
metade.

## Melhorias no sistema

### Antes do próximo programa

| # | Mudança | Onde |
| --- | --- | --- |
| S1 | Sem cota (ou após falhas seguidas), escolher só entre obras com vídeo salvo, na ordem da rotação. | `_selecionar_flashback` |
| S2 | Bloco de música sem faixa não gera fala: seguir a cadeia até a vinheta e avançar a etapa. No máximo 2 falas seguidas sem música. | `_resolver_musica_do_relogio`, `roteiro.py` |
| S3 | Sem cota, não apagar vídeo salvo nem marcar `sem_correspondencia`. | `song_service.py`, `music.py` |

Paliativo sem código: gravar em `musicas_permitidas` do programa 3 só as 97 obras que podem tocar sem busca (repete obras
tocadas nos últimos 30 dias). Altera dado de
produção e depende de S3 para não perder vídeos se a cota acabar por outro motivo.

### Em seguida

| # | Mudança |
| --- | --- |
| S4 | Resolver o catálogo fora do ar, de madrugada (antes das 05h, com a sobra da cota do dia), até todas as obras terem vídeo. |
| S5 | No ar, usar obra com vídeo salvo por padrão e reservar poucas buscas para pedidos; lembrar falha de busca por alguns dias. |
| S6 | Pedir ao Google aumento da cota da YouTube Data API. |
| S7 | Alerta ao operador (faixa no painel e notificação) para cota esgotada e para bloco sem música. |
| S8 | `relatorio_edicao` contar blocos de música sem faixa e o maior intervalo sem música. |
| S9 | Investigar as 19 falhas da primeira hora em músicas conhecidas. Hipótese a testar: o filtro `videoDefinition=high` exclui áudios oficiais. |

## Melhorias no conteúdo do programa

Avaliação pela rubrica de locução (sem comparação formal antes/depois).

| Problema observado | Exemplo | Proposta |
| --- | --- | --- |
| Instrução interna foi ao ar. | "Eu não vou inventar qual gíria virou título de música" (12:42) | Filtro de vazamento antes da voz. |
| Fato inventado. | "Tem gente fazendo aniversário hoje em Guabiruba" (13:00) | Bloquear aniversário, dedicatória e recado sem registro. |
| Comentários com o mesmo molde: música, "daquelas…", pergunta ao ouvinte. | "daquelas" em 6 de 13 falas; 9 de 13 com pergunta | Alternar o tipo de fecho (pergunta, serviço, chamada da próxima, nada) e limitar "daquelas". |
| Pouca informação sobre as músicas. | Falas sobre garfo, café e gíria | Ampliar o banco de fatos com fonte (hoje 21 obras para um repertório de 596). |
| Mesma vinheta o programa todo. | Só a 16 está ativa | Ouvir e ativar as vinhetas 18–22. |
| Convites sem retorno. | 4 chamadas de WhatsApp, nenhum pedido registrado | Mandar uma mensagem de teste durante o programa. Há 30 avisos de assinatura HMAC inválida no webhook hoje. |

## A conferir

- Entre 12:36 e 12:38 um bloco foi interrompido e oito preparos cancelados. Se ninguém pulou a faixa pelo painel,
  investigar.
- Cortes de música continuam sem análise no servidor (YouTube bloqueia o yt-dlp).

## Implementação de S1–S3 (04/12)

Código no working tree, sem commit nem deploy.

| Item | Como ficou |
| --- | --- |
| S1 | Sem cota, ou depois de 6 tentativas sem faixa, o Flashback percorre o catálogo na ordem da rotação e usa a primeira obra com vídeo salvo que cabe. Não analisa áudio nesse caminho: sem corte em cache, a faixa toca inteira. |
| S2 | Música sem faixa não gera fala: segue a cadeia até uma vinheta, ou uma pausa de até 5 s com a cama musical (tipo `pausa`, sem voz). No máximo 2 falas seguidas sem música. |
| S3 | Falta de cota não apaga vídeo salvo nem grava `sem_correspondencia`, inclusive quando a cota acaba só na consulta de duração ou o Redis não registra o bloqueio. |

As mudanças de relógio de S2 valem só para o formato `musical_curado`; os outros formatos seguem como antes.

Regras que a revisão acrescentou:

- Sobra menor que uma faixa inteira (200 s) é andamento normal da grade: segue a fala planejada, sem vinheta extra.
- Falta de faixa não antecipa intervalo, quadro nem encerramento em mais de 90 s. A cama segura e o bloco seguinte procura
  faixa de novo.
- A passagem de reserva antes de uma hora marcada é usada uma vez; antes disso ela se repetia a cada bloco até a hora.

Simulação de 2 h com o relógio piloto e dublês (catálogo de 34 faixas, sem voz nem YouTube reais):

| Faixas disponíveis | Antes | Depois |
| --- | --- | --- |
| 33 | 27 músicas, 17 falas | 27 músicas, 17 falas |
| 26 | 23 músicas, 28 falas, última música 13:42 | 25 músicas, 18 falas, última música 13:55 |
| 16 | 16 músicas, 101 falas, última música 13:07 | 16 músicas, 13 falas, última música 13:35, resto em pausa |

Limite conhecido: sem nenhuma faixa possível, o programa fica em vinheta e pausa, sem fala. Em programa sem música de
fundo, a pausa é silêncio. Não há alerta ao operador (S7).

## Voz parada em 04/12, por volta de 13:16

Fontes: logs do backend e `blocos_reproduzidos` entre 13:15 e 13:17.

- A geração de voz funcionou: ElevenLabs (`eleven_v4`) e `/live/3/tts` responderam 200.
- 13:15:45: um player começou o bloco 324 e não mandou mais sinal.
- 13:15:59 e 13:16:43: outro player tentou assumir e recebeu 409, porque o servidor reserva a transmissão por 60 s após
  o último sinal. A segunda tentativa faltava 1,5 s para a reserva expirar. Com 409, o painel encerra a transmissão.
- Não se sabe por que o primeiro player parou, nem o que aconteceu antes das 13:15 (não consultado).

Proposta, não implementada: no primeiro bloco da sessão, o painel esperar e tentar de novo enquanto a reserva do player
anterior não expira, avisando na tela, em vez de encerrar.
