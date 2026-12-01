# Locução de rádio, rotação de músicas e plano único (01/12/2026)

Pedido do dono do produto depois de ouvir os programas: (1) as mesmas músicas em todo programa; (2) falas pequenas, soltas,
sem contexto e sem pique de rádio; (3) um plano só, sem escolha de modelo (Claude + ElevenLabs v4).
Skill com as decisões: `.claude/skills/locucao-de-radio/SKILL.md`.

## 1. Causas

| Sintoma | Causa no código |
|---|---|
| Mesmas músicas | `_selecionar_flashback` sorteava de uma lista fixa de 36 obras (`RESERVA`, copiada para `programa.musicas_permitidas`) e só olhava o histórico do **próprio programa** (Redis, expira em horas). O histórico da rádio inteira (`MusicaHistorico`) só valia no caminho não curado |
| Falas de 3 a 6 s | `MUSICAL_CURADO.unidades`: anúncio 5–15 s, retomada 5–10, identificação 3–8, comentário 15–30; a direção mandava "artista e título". Fala sem contexto era o resultado esperado |
| "Artista, Título." solto | `geracao.py` prefixava a faixa quando o modelo esquecia o título |
| Várias opções de modelo | 12 combinações texto+voz em `app/billing/combinacoes.py`, todas oferecidas no painel; a escolha gravada vence o padrão (`modelo_efetivo`) |

## 2. O que mudou

**Rotação cíclica** (`musical_curado.ordenar_por_rotacao`, `router._ultimas_execucoes_da_radio`): obra nunca tocada primeiro, depois a
mais antiga, histórico de todos os programas da rádio em 30 dias, empate por dia aleatório; duração só desempata dentro do terço mais
descansado. Reserva de 36 para 146 obras (1970–1999). Programa já configurado guarda a lista antiga em `musicas_permitidas`: ver pendência 1.

**Link de rádio** (`formatos.MUSICAL_CURADO`): unidades música 12/17/26 s, retomada 10/15/24, identificação 5/8/12, comentário 22/34/48,
chamada 20/30/42, abertura 25/35/48, encerramento 20/28/38 (mín/alvo/máx). Direção: 3 a 5 frases ligadas (reação ao que tocou → gancho →
artista e título como entrada), "você", sem frase solta. Hora certa deixou de ser sorteada a cada bloco, nome da rádio não repete em falas
seguidas, história sem fonte ("dizem que nasceu…", "abre o disco") sai em `restringir_fatos`. A faixa esquecida pelo modelo entra no fim
("A seguir, X, de Y."), não como fragmento na frente.

**Plano único**: `locufy` = `settings.plano_modelo_texto` (Sonnet 5.5) + `eleven_v4`. `ia_combinacoes=["locufy"]`, `llm_model=claude-sonnet-5-5`,
migração `plano_unico_20261201` leva todas as escolhas gravadas para o plano (uma vez; adia sem tarifa dos dois modelos). Painel mostra o plano
fixo, sem lista de modelos nem "dá para trocar depois". As outras combinações seguem só como definição, para ler dados antigos.

## 3. Pesquisa (como rádio de verdade faz)

- Ritmo vale mais que tamanho; os 7–10 s iniciais decidem se o ouvinte fica; não encher; falar sobre a introdução (ramp) quando há espaço.
  Quebras de música úteis em torno de 14 s a 35 s; uns seis breaks por hora em estações com locutor.
- Separação de repetição: 4 h (hits) a 8 h (clássicos) entre execuções da mesma obra. Aqui o ciclo fecha pelo tamanho do pool (146 obras, ≈ 13
  por hora: cerca de 11 horas de programa sem repetir).
- Fontes: radioinsight.com ("if i had six breaks an hour", "talking about talking over music"), allaccess.com ("how long is the perfect
  break"), Wikipedia "Rotation (music)", Live365/CloudRadio (separação em minutos).

## 4. Validação

| Item | Resultado |
|---|---|
| `ruff check app tests` | limpo |
| `pytest` completo | 2868 passaram, 3 ignorados (antes das duas últimas correções de texto; `test_musical_curado.py` 35 passam depois) |
| `vitest` + `tsc` | 461 passaram, tsc limpo |
| Simulação fake 1 h (`musical_curado`) | 0 falas abaixo do mínimo, 0 anúncio sem confirmação, 0 promessa vencida |
| Simulação com LLM real (A/B, aprovada no chat) | ver seção 5 |

## 5. A/B de modelo (simulação de 1 h, só texto, TTS estimado)

Fixture `musical_adulto` com `--formato musical_curado`. Sonnet 5.5 sem relógio (como o programa 3 em produção): 21 falas, 12,4 % da hora
(≈ 7,4 min), links de 15 a 22 s, nenhum vazamento. Defeitos achados e corrigidos: hora em 15 de 21 falas, rádio citada em toda fala, história
inventada. Haiku 5.5: texto correto, porém mais genérico, 4 reescritas em 9 falas contra 2 em 8 no Sonnet (rodada com relógio A).
Custo de LLM estimado por hora: Sonnet 5.5 ≈ US$ 0,25; Haiku 5.5 ≈ US$ 0,02; Opus 5 era ≈ US$ 1,17 (30/11). Escolha: **Sonnet 5.5**, porque a
economia do Haiku (≈ US$ 0,23/h) é pequena perto do risco de fato inventado; trocar é um valor de configuração.

## 6. Custo esperado

Fala sobe de ≈ 4 min para ≈ 7 a 8 min por hora. Voz Eleven v4 a US$ 0,10 por mil caracteres: ≈ US$ 0,7 a 0,8/h (era 0,38). LLM cai de 1,17
para ≈ 0,25–0,4. Total medido (musical com locutor, sem cache) ≈ US$ 1,0/h, abaixo dos US$ 1,55 de 30/11. O custo varia muito com o tipo de programa: ver
o doc de custo por tipo.

## 7. Pendências (dependem de você)

1. **Produção**: nada foi commitado nem aplicado. Para o programa 3 usar a reserva ampliada: `configurar_flashback --aplicar` (backup automático).
2. **Tarifas**: antes do deploy, `scripts/publicar_tarifas_referencia.py` (ou publicar no admin) para `claude-sonnet-5-5` e `eleven_v4`, senão o
   catálogo fica vazio e a migração adia. `.env.backend` da OVH: remover `LLM_MODEL_FALAS_CURTAS` e deixar `LLM_MODEL=claude-sonnet-5-5`.
3. ~~Site~~ feito: preço por tipo de programa (R$ 3,66 a R$ 22,45 por hora) medido com LLM real em
   `docs/analises/2026-12-01-custo-por-tipo-de-programa.md`.
4. **Escuta humana** de 2 a 3 programas com TTS real antes de aprovar (a simulação mede texto, não voz). Rodar `--modo completo` custa ElevenLabs.
5. Cache de prompt em produção continua sem leitura medida (ver `docs/analises/2026-12-01-flashback-30-11.md`).
