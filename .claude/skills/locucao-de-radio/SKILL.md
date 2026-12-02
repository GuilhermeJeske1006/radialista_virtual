---
name: locucao-de-radio
description: Plano único de locução da Locufy (Claude + ElevenLabs v4), regras do link de rádio (tamanho, estrutura, pique) e da rotação cíclica de músicas. Use ao mexer em orçamento de fala, direção do formato musical_curado, escolha de modelo/voz, combinações do painel, repertório ou ao avaliar se a locução soa como rádio de verdade.
---

# Locução de rádio da Locufy (plano único)

Decisões de 01/12/2026, a pedido do dono do produto. Complementa `referencia-radio` (regras editoriais) e
`avaliar-locucao` (juiz). Não repita aqui o que elas já dizem.

## 1. Um plano só

- O cliente **não escolhe modelo**. Combinação oferecida: `locufy` = texto `settings.plano_modelo_texto` + voz
  `settings.plano_modelo_voz` (`eleven_v4`). Código: `app/billing/combinacoes.py::plano_unico`, `settings.ia_combinacoes`.
- As demais combinações (`premium`, `agil`...) continuam **definidas** só para ler escolhas antigas e comparar em
  scripts; não são oferecidas. Não reative sem pedido do usuário.
- Sem divisão modelo principal x econômico: `LLM_MODEL` = modelo do plano; `LLM_MODEL_FALAS_CURTAS` fica vazio.
- Escolhas gravadas migram por `app/db/migrations/plano_unico_20261201.py` (uma vez; adia sem tarifa vigente dos
  dois modelos). Antes de ligar em produção: `scripts/publicar_tarifas_referencia.py` (tarifa dos modelos do plano).
- Trocar o modelo do plano = mudar `plano_modelo_texto`, rodar o A/B (seção 4) e a migração se as contas já
  migraram (nova versão de migração, não editar a antiga).

## 2. Como soa uma locução de rádio de verdade

Pesquisa (fontes no fim) + `docs/pesquisa-radio-locufy.md`:

- Ritmo vence tamanho: break de música útil gira em torno de 10 a 35 s; os 7 a 10 primeiros segundos decidem se o
  ouvinte fica. Não encher para preencher; também não cortar até virar fragmento.
- Estrutura do link: **back-announce** (reage ao que acabou de tocar) → **gancho** (fato verificado ou o que a
  música faz sentir) → **front-announce** (artista e título confirmados como entrada da música). Frases ligadas.
- Falar com UMA pessoa ("você"), energia de quem gosta do que toca, tamanhos de frase variados.
- Nunca: frase solta, só artista e título, bordão sem contexto ("Manda ver!"), fato sem fonte, promessa sem evento.

Números (em `app/live/formatos.py::MUSICAL_CURADO.unidades`, mín/alvo/máx em segundos):
música 12/17/26 · retomada 10/15/24 · identificação 5/8/12 · comentário 22/34/48 · chamada 20/30/42 ·
abertura 25/35/48 · encerramento 20/28/38. Cerca de 8 min de fala por hora (8 a 18 % da hora).
O mínimo é conferido (`checar_duracao_minima`): fala curta demais vira reescrita única.

## 3. Rotação cíclica de músicas

- `musical_curado.ordenar_por_rotacao`: nunca tocadas na janela primeiro, depois a mais antiga; empate por dia
  aleatório. Histórico = `MusicaHistorico` de **todos os programas da rádio** (`ROTACAO_DIAS`=30), reconhecendo a
  obra pelo título do vídeo ou canônico (`ultima_execucao`).
- A duração só desempata dentro do terço mais "descansado" (`_JANELA_ROTACAO_MIN`), para não atropelar a rotação.
- Reserva (`RESERVA` + `app/live/reserva_ampliada.py`) tem 596 obras 1970–1999 (≈ um mês de programa de 2h);
  acima de 60 obras o LLM recebe só o resumo (locutor) ou os artistas (classificador). Obra nova: conferir em catálogo.
  Programa com `musicas_permitidas` própria usa a lista dele. Para
  um programa já configurado receber a reserva ampliada: `python -m app.live.configurar_flashback --aplicar`
  (muda dado de produção: pedir OK; backup automático).
- Padrão de separação em rádio real: 4 a 8 h entre repetições de uma obra; aqui o ciclo fecha pelo tamanho do pool.

## 3b. Preço por tipo de programa

O custo depende de quanta fala o tipo de programa tem (enxuto ≈ R$ 3,66/h, popular ≈ R$ 6,71, musical com locutor ≈ R$ 11,08,
variedades ≈ R$ 22,45; 2× o custo, câmbio 5,50). Fonte única: `app.billing.combinacoes.PERFIS`, medidos em simulação com LLM real
(`docs/analises/2026-12-01-custo-por-tipo-de-programa.md`). Ao mudar modelo, tarifa, orçamento de fala ou prompt: remedir (`simular_hora.py
--modo llm` com as linhas `llm_consumo`), atualizar `PERFIS` e rodar `backend/scripts/gerar_precos_landing.py` (regrava `landing-page/config.js` e
os trechos `<!--preco:...-->` do `index.html`; `tests/test_precos_landing.py` falha se ficar desatualizado). Nunca escrever preço à mão no site.

## 4. Como validar (nesta ordem)

1. `cd backend && .venv/bin/ruff check app tests && .venv/bin/python -m pytest tests -q` (sem rede).
2. `cd frontend-painel && npx vitest run && npx tsc --noEmit`.
3. Simulação sem custo: `backend/scripts/simular_hora.py --modo fake` (mecânica: relógio, orçamento, rotação).
4. **Com custo (pedir aprovação, informar estimativa):** `--modo llm` para o modelo candidato vs o atual, juiz
   `avaliar-locucao` + escuta. Critérios: nenhuma fala abaixo do mínimo, sem fato inventado, sem fecho repetido,
   frases conectadas, custo/h ≤ o medido antes (US$ 1,55 em 30/11).
5. Escuta humana de 2 a 3 programas antes de dar como aprovado (decidir voz e texto por escuta, não só métrica).

## Fontes da pesquisa de 01/12/2026

- Break curto e pace: radioinsight.com "if i had six breaks an hour"; allaccess.com "how long is the perfect break".
- Talk up the intro/ramp: radioinsight.com "talking about talking over music".
- Separação/rotação: Wikipedia "Rotation (music)"; Live365/CloudRadio (separação mínima de repetição em minutos).
