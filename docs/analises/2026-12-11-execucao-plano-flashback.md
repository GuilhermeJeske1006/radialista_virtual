# Execução do plano de melhoria do Flashback

Data: 11/12/2026. Referência: [auditoria da edição de 10/12](2026-12-11-auditoria-flashback-10-12.md).

## Alterações implementadas

| Frente | Resultado no código | Limite de validação |
| --- | --- | --- |
| Abertura | Apresentação com mínimo de 20 s permite vinheta de 20 s na janela de 40 s. | Testes com peças de 12 e 20 s; duração efetiva da voz ainda deve ser acompanhada. |
| Grade comercial | Prévia autenticada usa o mesmo espelho e seleção de peças do motor. Mostra ordem, IDs, duração, horário local e avisos de peças ausentes ou janela curta. | Não cadastra patrocinadores nem altera compromissos comerciais. |
| Encerramento | Vinheta final recebe bloco, token e evento próprios. Player informa início e resultado; confirmação depende do fim do áudio. Cancelar a despedida preparada cancela sua vinheta. | Não comprova reprodução acústica da edição antiga. |
| Rodízio | Validada a correção já existente para continuidade entre edições, reinício e duas semanas úteis. | Cobertura verificada nos pools testados; não constitui garantia para qualquer tamanho e calendário. |
| Período musical | “Epitáfio” corrigida para 2001. Flashback rejeita obras sem metadados de período e fora de 1970–1999. | Obra sem ficha sai da seleção até correção do catálogo. |
| Separação de artista | Seleção consulta início confirmado ou previsto dos blocos, incluindo fila preparada. Bloco cancelado não bloqueia artista. Histórico antigo permanece como compatibilidade. | Avaliação continua dependendo da telemetria que o player envia. |
| Texto e voz | Memória editorial passa a 32 entradas por categoria e 14 dias. Instruções alternam três construções; abertura demonstrativa saturada aciona a revisão já existente. | Meta de 25% é orientação com revisão limitada; precisa ser medida nas próximas edições. Não há troca automática de identidade vocal. |
| Custos | Ledger preserva estimativa do fornecedor, câmbio e estado de conciliação. TTS usa custo do fornecedor separado da tarifa comercial. Falhas sem resposta ficam com custo desconhecido. | Estimativa não é fatura conciliada. Preços cobrados não foram alterados. |
| Margem | Relatório separa base comercial, reserva, receita, preço simulado e custo absorvido por isenção. Sem estimativa completa ou receita, margem fica indisponível. | Infraestrutura, tributos e amortização não estão incluídos. |
| Preparação | Preparo do programa recebe programa e ocorrência. Derivações musicais do worker recebem programa de origem e fase compartilhada, com contexto restaurado após erro. | Preparação reutilizável aparece separada; sem rateio arbitrário para uma edição. |
| Catálogo | Prévia do programa curado mostra contagens de pendências de vídeo, identidade, duração e análise de cortes, sem buscar vídeos nem gerar conteúdo pago. | Conferência é leitura do catálogo e cache; não prepara automaticamente todos os áudios faltantes. |
| Qualidade e otimização | Relatório distingue silêncio desconhecido de zero, contabiliza vinhetas sem texto por ID, mede fórmulas de abertura e custo de referência por fala no ar. Expõe custo conhecido de chamadas falhas. | Escuta, níveis e naturalidade exigem gravação. Cache e revisão existentes foram preservados. |

## Como conferir a grade

Abra a edição do programa, salve horários, vínculos de patrocinadores e vinhetas. No editor de relógio, use **Conferir grade e peças**. A conferência considera as peças e os horários salvos e o relógio exibido; não grava esse relógio.

A API correspondente é `POST /config/programas/{id}/previa-relogio`, com `{"relogio": {...}, "data": "2026-12-10"}`. Data omitida usa o dia atual no fuso da rádio. A conta só acessa seus programas.

Cada janela comercial deve comportar a soma de ida, spots e volta. Aviso de janela curta exige ajuste editorial antes do ar; o motor pode deixar de executar peças que não cabem. A prévia não transforma aviso em promessa de exibição.

## Verificação

Testes usam banco temporário, dublês de provedores e player simulado. Não realizam cobrança, geração paga ou transmissão de teste em produção.

Resultado: **433 testes de backend passaram em 108,43 s**. A checagem TypeScript passou. Os três arquivos de teste do painel somam **13 testes aprovados**, incluindo áudio final indisponível sem confirmação falsa. Depois do ajuste da exibição de horário e inclusão da duração da vinheta final na prévia, os 18 testes de auditoria/configuração e os cinco testes do editor também passaram.

Comandos de backend, dentro de `backend/`:

```sh
.venv/bin/python -m pytest -q \
  tests/test_auditoria_flashback.py tests/test_as_run.py \
  tests/test_config_relogio.py tests/test_simulacao_flashback_piloto.py \
  tests/test_musical_curado.py tests/test_relatorio_edicao.py \
  tests/test_consumo_flex.py tests/test_economia_ia.py tests/test_tts_client.py \
  tests/test_live_prewarm.py tests/test_live_relogio_proxima.py \
  tests/test_live_relogio_obrigacoes.py tests/test_live_router.py \
  tests/test_atendimento_ouvintes.py tests/test_topics_derivador.py
```

Comandos do painel, dentro de `frontend-painel/`:

```sh
npx tsc --noEmit
npx vitest run hooks/__tests__/useLiveEngine.asRun.test.ts \
  hooks/__tests__/useLiveEngine.patrocinador.test.ts \
  components/__tests__/RelogioHoraEditor.test.tsx
```

Casos adicionados: abertura de 40 s, ordem comercial, janela curta, ausência de patrocinadores, período desconhecido, início real do artista, cancelamento de reserva, fórmula editorial repetida, isenção, margem incompleta, estimativa persistida e idempotente, isolamento do contexto do worker, vinheta sem texto e encerramento com confirmação independente.

## Pendências externas e publicação

**Não houve implantação nem alteração de dados de produção nesta execução.** As alterações permanecem no workspace para revisão e publicação conjunta de backend e painel.

Não existem patrocinadores na configuração auditada. Faltam os arquivos ou anunciantes reais, a ordem e os horários contratados para cadastrar e vincular as peças, atribuir os papéis de ida e volta e ajustar as janelas. Esses dados foram solicitados ao responsável; não foram inventados.

Depois da implantação, acompanhar uma edição completa com o painel atualizado e gravação da aba autorizada pelo operador. Conferir abertura, ida, cada spot, volta, transições e encerramento contra o as-run. Checar custo estimado contra fatura do fornecedor antes de declarar margem conciliada.

Os dados antigos sem custo ou telemetria continuam desconhecidos. A mudança não reconstrói reprodução ou faturamento sem evidência.
