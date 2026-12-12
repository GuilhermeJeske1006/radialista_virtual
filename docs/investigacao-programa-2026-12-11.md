# Flashback do Meio-Dia — investigação de 11/12/2026

## Escopo e método

Programa 3, das 12h às 14h. Todos os horários abaixo usam America/Sao_Paulo.
Inspeção de produção por SSH: logs do backend/PostgreSQL, estado dos containers e SQL
com `default_transaction_read_only=on`. Nenhuma configuração de produção foi alterada.
Código local e imagens em produção apontam para `fcd8dfadf98447eb5b9774938301ee269e62b2fa`.
As confirmações são declarações do player; não houve escuta de uma gravação integral.

## Conclusões e limites

1. As vinhetas estavam cadastradas e vinculadas. O relógio ativo, porém, prevalece
   sobre `estrutura_blocos`. Inserir vinhetas nessa estrutura não cria novos horários
   de passagem no relógio. A expectativa criada pela edição diverge da execução.
2. A abertura manual 31 divide o pool com a automática 15. A rotação por data escolheu
   a automática hoje. Não existe, nesse caminho, prioridade exclusiva da manual.
3. A interrupção final coincide com perda de autenticação às 13h15min28s. O cliente
   redireciona para login ao receber 401, encerrando o player que roda na página.
   É a explicação mais sustentada; não há telemetria do navegador para confirmar
   navegação, perda do cookie, suspensão da aba ou o instante exato em que o som cessou.
4. Não há evidência suficiente para chamar isso de expiração normal da sessão.
   Houve login às 11h29min53s e o prazo configurado em produção é de 10.080 minutos
   (sete dias). Os 401 não vieram acompanhados do aviso de token inválido/expirado;
   isso favorece ausência de credencial, sem provar como ela se perdeu.
5. Dois deadlocks reais geraram respostas 500 durante o programa. Houve geração
   bem-sucedida depois de ambos: eles não explicam sozinhos a parada final.

## Linha do tempo observada

| Horário | Evidência |
|---|---|
| 09:24:16 | Backend iniciou; zero reinícios e `OOMKilled=false` na inspeção. |
| 11:29:53 | Login respondeu 200. |
| 11:30:14 | Inserção em lote de vinhetas no programa registrada como `por_blocos`. |
| 11:58:32 | Abertura automática 15 preparada; confirmação às 12:00:12. |
| 12:11:21 | `/proxima` respondeu 500 por deadlock no PostgreSQL. |
| 12:18:12 | Player confirmou vinheta manual 55. |
| 12:44:16 | Player confirmou vinheta manual 56. |
| 12:44:17 | Segundo `/proxima` com 500 por deadlock. |
| 13:13:41 | Último bloco concluído: comentário; começou a música seguinte. |
| 13:13:47 | Última resposta 200 de `/proxima` nos logs coletados; comentário preparado para depois. |
| 13:15:22 | Última atualização persistida do bloco musical 580, ainda `reproduzindo`. |
| 13:15:28 | Seis consultas de ouvintes responderam 401. |
| 13:16:22 | Consultas de onboarding, no-ar e notificações também responderam 401. |

O backend continuou respondendo ao health check após os 401. Não houve encerramento
confirmado do programa. Restaram três blocos preparados e uma música sem desfecho.
O as-run contém 33 blocos confirmados: 19 músicas, 11 falas e três vinhetas.

## Por que as vinhetas não seguiram a edição

O programa tem 27 vínculos explícitos: 26 passagens e uma abertura manual. As peças
automáticas ativas também entram no pool: passagem 16 e abertura 15. As peças manuais
estão ativas, com status `pronta` e caminho de áudio cadastrado. Não foi validada a
integridade de cada arquivo de áudio nesta investigação.

O relógio tem somente duas janelas explícitas de passagem por hora: 18:35 e 43:10.
São quatro oportunidades nas duas horas, sujeitas à decisão temporal do planejador.
A rotação usa a data da edição, e não a sequência mostrada em `estrutura_blocos`.
Reproduzindo a fórmula com a data e a ordem do pool de produção:

- Abertura: pool `[31, 15]`; resultado de hoje: **15**.
- Passagens das duas horas: **55, 56, 57, 16**.
- O as-run confirma 55 e 56; 57 ficou preparada e sem confirmação.

Assim, houve reprodução das vinhetas manuais, mas com frequência e escolha diferentes
da expectativa. Não há evidência de que todas as vinhetas inseridas seriam executadas
hoje: o relógio não contém espaço para isso.

Referências: `backend/app/live/roteiro.py:235`,
`backend/app/live/router.py:2145`, `backend/app/live/relogio.py:680` e
`backend/app/vinhetas/rotacao.py:29`.

## Interrupção e concorrência

`frontend-painel/lib/api.ts:56` navega para `/login` em qualquer 401 fora do login.
O loop de transmissão está no navegador. A limpeza em
`frontend-painel/hooks/useLiveEngine.ts:2428` encerra timers e players ao desmontar.
Uma consulta auxiliar de ouvintes pode, portanto, derrubar toda a transmissão.
`apiFetchComTimeout` trata 401 de forma diferente, sem essa navegação: falta uma
política única de recuperação da sessão.

Os logs do PostgreSQL mostram concorrência entre INSERT de as-run/bloco, que precisa
de lock referencial no programa, e uma transação esperando `accounts ... FOR UPDATE`.
O caminho do evento do player bloqueia Programa antes de registrar o evento da conta;
há um ciclo entre locks de conta e programa. A correção deve padronizar a ordem em
todos os caminhos envolvidos, incluindo os locks implícitos de chaves estrangeiras.
SQLite não reproduz essa concorrência do PostgreSQL.

Também ocorreram recusas do extrator de áudio do YouTube com “Sign in to confirm
you’re not a bot”. São uma fragilidade adicional da fonte musical; não há evidência
de que tenham causado a perda final de autenticação.

## Plano de melhoria, em ordem de entrega

1. **P0 — Proteger a transmissão da perda de sessão.** Unificar o tratamento de 401;
   implementar recuperação de sessão com validação no servidor e sem loop infinito.
   Durante o ao vivo, preservar mídia preparada e mostrar reautenticação sem navegar
   automaticamente. Pedidos sem autenticação continuam bloqueados. Registrar motivo
   de falha como credencial ausente, expirada ou inválida, sem gravar o token.
   Aceite: forçar 401 numa consulta auxiliar durante música e comprovar continuidade
   da mídia preparada, aviso e recuperação; testar também sessão revogada.
2. **P0 — Corrigir deadlocks.** Mapear a ordem dos locks de conta/programa/bloco,
   padronizá-la e encurtar transações. Retentar somente transações abortadas por
   deadlock, com limite e idempotência; não repetir geração paga já concluída.
   Aceite: teste de integração com PostgreSQL real executando geração e eventos do
   player simultaneamente, sem 500 nem blocos/eventos duplicados.
3. **P1 — Tornar a programação audível previsível.** Exibir qual modo governa o programa
   e uma prévia da edição com nomes e horários das vinhetas. Ao inserir no relógio,
   permitir distribuir passagens em limites de blocos musicais, com frequência
   configurável. Definir preferência explícita por abertura manual ou automática.
   Aceite: prévia e execução escolhem os mesmos IDs, sem peças consecutivas indevidas
   nem conflito com encerramento e horários obrigatórios.
4. **P1 — Detectar e recuperar interrupções.** Monitorar heartbeat e avanço do áudio;
   alertar antes de um minuto sem sinal, com tolerância definida. Registrar
   visibilidade, congelamento/navegação, falha de reprodução e causa de parada.
   Na volta, reconciliar blocos com o servidor e retomar da hora atual sem repetir
   notícias, músicas concluídas ou peças vencidas. Não confirmar reprodução por timeout.
   Aceite: ensaios com aba oculta, suspensão, rede perdida e recarga, com estado correto
   e diagnóstico explícito; suspensão total do navegador permanece uma limitação.
5. **P2 — Execução contínua independente do painel.** Se o requisito for transmitir com
   tela fechada ou computador suspenso, migrar execução para um serviço dedicado.
   Incluir fila durável, liderança única por programa e fonte musical autorizada
   disponível nesse ambiente. Um worker de geração sozinho não mantém o áudio no ar.
   Aceite: fechar o painel durante ensaio de duas horas, manter saída e encerramento
   no horário e permitir reconectar o painel sem iniciar uma segunda transmissão.

## Validação inicial, antes da implementação

- 85 testes existentes passaram: `test_inserir_blocos_programas.py`,
  `test_live_relogio_proxima.py` e `test_live_relogio.py`.
- 12 testes existentes de `frontend-painel/lib/__tests__/api.test.ts` passaram.
- Reprodução determinística da escolha de abertura/passagens bateu com os IDs observados.
- Esses testes não demonstram continuidade sob suspensão nem ausência de deadlocks
  em produção. Os ensaios de aceitação acima ainda precisam ser implementados.
- Nessa etapa, código de produto e produção permaneceram inalterados. A implementação posterior está descrita abaixo.

## Implementação local entregue

O destino de áudio informado foi a saída do computador da rádio, integrada ao software de transmissão. Para esse cenário, foi criado um executor Electron local. Não foi feita publicação em produção nem instalação no computador da rádio.

- **Sessão:** todos os clientes HTTP compartilham o tratamento de 401. Durante o ao vivo, a tela preserva a reprodução preparada e pede login no próprio painel. A renovação de sessão exige credencial ainda válida; sessão expirada, ausente, inválida ou usuário inativo continua bloqueado. Os motivos são registrados sem tokens. A reconexão valida a mesma conta e descarta preparos futuros para recalcular a sequência pela hora atual.
- **Banco:** locks de conta e programa usam `FOR NO KEY UPDATE`, compatível com os locks referenciais dos INSERTs. Eventos do player e reserva de liderança têm retentativa limitada a três tentativas para deadlock/serialização. Geração paga não entra nessa retentativa.
- **Vinhetas:** o relógio prioriza abertura vinculada manualmente, com opção explícita para voltar à rotação mista. A prévia mostra nomes e IDs das peças selecionadas. O editor permite adicionar passagem a cada uma, duas ou três janelas musicais ajustáveis, reservando 15 segundos sem deslocar os inícios existentes. Alterações na grade exigem salvar a configuração; a grade em produção não foi modificada.
- **Diagnóstico:** heartbeat informa visibilidade, conectividade, atraso do timer, avanço da voz e uso do executor. O servidor retém os últimos 12 diagnósticos por bloco. O painel avisa após mais de 45 segundos sem confirmação. Timeout não confirma execução nem encerra bloco automaticamente.
- **Liderança:** clientes atualizados reservam o programa antes da IA. Outra identidade recebe 409 sem gerar texto ou TTS de contingência. Reserva sem bloco vence em 120 segundos; com bloco, em 60 segundos. Clientes antigos sem `player_id` ainda são aceitos por compatibilidade; é necessário atualizar todos os players para cobrir essa etapa anterior à geração.
- **Executor:** mantém áudio com a janela oculta, bloqueia repouso automático e recupera crash do renderizador e falha de carregamento com espera crescente. Mantém identidade no perfil local durante recargas e reinícios. Usa os blocos persistidos e a reconciliação existentes da API. Instruções: [executor-radio/README.md](../executor-radio/README.md).

## Verificação após implementação

- Backend: **305 testes passaram**, incluindo autenticação, transmissão, relógio, configuração e geração. A integração usou PostgreSQL 16 descartável, isolado de produção. A concorrência real entre geração e heartbeat não deadlockou; os demais testes PostgreSQL também passaram, sem skips.
- Frontend: **493 testes passaram em 86 arquivos**; TypeScript e build de produção do Next.js concluídos. Os testes cobrem continuidade com sessão recusada, login incorreto, recuperação da mesma conta, alerta de heartbeat, distribuição das passagens e bloqueio de um segundo player sem TTS de contingência.
- Executor: **3 testes unitários passaram**. Smoke test com Electron real passou no macOS: janela oculta com relógio de áudio avançando, sandbox, identidade estável, bloqueio de repouso, crash forçado do renderizador e perda real de conexão durante carregamento, seguidos de recuperação.
- A escolha de abertura na prévia é comparada diretamente com a seleção do player, incluindo nome e ID.

## Limites e homologação pendente

O ensaio do executor usa áudio com ganho zero. Não comprova passagem pela placa de som, cabo virtual ou encoder da rádio. Esses componentes dependem do computador e do software de transmissão utilizados. Ainda faltam instalação nesse computador, configuração da saída e ensaio de duas horas com retorno audível, encerramento no horário e reconexão do painel.

Não foram configurados pacote assinado, inicialização automática com o sistema ou supervisor externo para crash do processo principal. Suspensão forçada, desligamento, falta de energia e indisponibilidade prolongada da rede continuam interrompendo áudio. O bloqueio de repouso automático não impede suspensão manual.

O catálogo musical ainda depende da disponibilidade da fonte atual. A recusa do extrator YouTube exige uma decisão sobre fonte autorizada e disponível; não foi contornada nem foi substituído o catálogo sem definição da rádio. A investigação aponta perda de sessão como hipótese forte para a parada observada, mas não comprova expiração normal do JWT.

Não há promessa de áudio infinito sem autenticação: só o conteúdo já preparado pode continuar durante a reconexão. Diagnósticos enviados enquanto a rede está completamente indisponível podem não chegar ao servidor. Esta entrega não contém uma nova fila de áudio offline durável nem comprova todos os aceites do plano original em ambiente real.
