# Plano de execução das melhorias do Flashback do Meio-Dia

**Base de comparação:** edição de 2 de dezembro de 2026, Guabiruba FM, das 12h às 14h. O primeiro bloco foi preparado às 11h58 e o encerramento foi confirmado às 13h59, no horário de Brasília.

A primeira entrega é tornar confiável o registro do que tocou. A seleção musical, as retomadas e o relatório de custo passam a usar a mesma edição como referência. Com isso, o piloto de duas horas pode medir o efeito do relógio e da cadência do locutor antes de testar uma voz mais barata.

## Linha de base

| Indicador | Edição de 2 de dezembro |
| --- | --- |
| Registro do player | 49 blocos entregues, 46 confirmados e 3 sem retorno. |
| Música | 26 eventos musicais confirmados. “One”, do U2, teve erro registrado e confirmação tardia. A reprodução integral ficou indeterminada. “I’m Still Standing” ficou sem confirmação. |
| Participação | Zero pedidos registrados para o programa. Uma fala agradeceu por um envio. |
| Repetição | Dos 47 blocos preparados com texto, 23 continham “depois”, 20 mencionavam “almoço” e 11 usavam “Aumenta esse volume”. |
| LLM | 107 chamadas bem-sucedidas e 734.961 tokens. Foram 312.155 de entrada normal, 15.032 de saída, 26.308 de escrita e 381.466 de leitura de cache. |
| Voz | 41 sínteses Eleven v4 e 10.757 caracteres. Sínteses incluem material que pode ter ficado no preparo. |
| Custo direto reconciliado | US$ 1,673387, cerca de **R$ 9,20 por edição** ou **R$ 4,60/h**, ao câmbio interno de R$ 5,50 por dólar. |
| Custo calculado nos logs | US$ 1,888527, cerca de R$ 10,39. A voz foi calculada a US$ 0,10 por mil caracteres, enquanto a métrica da ElevenLabs correspondeu a US$ 0,08. |
| Cobrança da edição | **R$ 0,00** pela isenção da conta. Aplicar 2× sobre o custo reconciliado daria cerca de **R$ 9,20/h** para uma conta pagante. |

Dois timeouts da Anthropic ficaram sem unidades retornadas. O custo reconciliado cobre o uso observado e serve de base para comparar o piloto. [Preços da Anthropic](https://platform.claude.com/docs/en/about-claude/pricing) · [Preços da ElevenLabs](https://elevenlabs.io/pricing/api) · [Estimativa do Locufy por perfil](analises/2026-12-01-custo-por-tipo-de-programa.md)

## Ordem das entregas

| Fase | Itens | Condição para avançar |
| --- | --- | --- |
| 1. Reprodução e locução | 1, 3 e 4. Iniciar a medição do item 9. | Reproduzir em teste os casos de substituição, confirmação tardia, cancelamento no preparo e fila vazia. |
| 2. Preparação e programação | 2, 5, 6, 7 e 8. | Montar duas horas de grade com faixas e reservas prontas. Rodar simulação e ensaio de player antes do piloto. |
| 3. Conciliação e comparação de voz | Concluir o item 9 e executar o item 10. | Fechar o custo de uma edição piloto com o modelo atual e comparar amostras antes de testar Turbo no programa. |

A numeração dos itens segue a auditoria. A preparação do catálogo pode começar junto com a fase 1. A atualização comercial depende da confirmação da unidade e da tarifa contratadas com o provedor.

## Fase 1 — Reprodução e locução

### 1. Registrar a execução real do player

- Atribuir um identificador a cada edição, preservando o acesso a eventos de edições anteriores. Relacionar bloco planejado, tentativa de reprodução e faixa efetiva. Registrar timestamps, duração e motivos de falha, interrupção, substituição ou cancelamento.
- Correlacionar o retorno do player com a tentativa que o originou. Um retorno repetido deve ser idempotente. Uma confirmação tardia da tentativa original deve ficar no diagnóstico sem substituir o resultado da faixa que a sucedeu.
- Manter uma reserva temporária para faixas na fila. Alimentar a rotação persistente a partir da reprodução confirmada. Liberar a reserva quando um bloco é cancelado ou expira.

**Aceite.** O cenário de “One” preserva o erro e mostra o desfecho da substituição. “I’m Still Standing” permanece com reprodução indeterminada no histórico da edição auditada. Uma faixa preparada e cancelada em nova edição fica disponível para a próxima seleção.

### 3. Usar o histórico confirmado nas falas

- Enviar às retomadas e aos comentários a última faixa confirmada. Proteger o anúncio com a identidade da faixa programada e revalidar a associação quando a fila mudar. Invalidar apenas as falas que dependem da faixa substituída.
- Se o anúncio já tiver tocado, registrar a divergência e usar uma transição neutra ou uma correção breve quando houver tempo de locução. A reprodução deve seguir com uma reserva pronta.

**Aceite.** Preparar e cancelar uma faixa como “Heaven Is a Place on Earth”, de Belinda Carlisle. A retomada seguinte usa o histórico confirmado. Quando a troca ocorre antes da fala, o áudio da faixa anterior sai da fila.

### 4. Vincular participação a um pedido real

- Permitir agradecimento, dedicatória ou nome de ouvinte quando houver um pedido ou recado autorizado e associado ao bloco. Com fila vazia, usar convite aberto ou deixar a música seguir conforme o relógio.
- Atualizar o pedido como atendido com o evento de reprodução correspondente. Quando a faixa solicitada estiver indisponível, manter o desfecho explícito na fila e seguir com a programação.

**Aceite.** Cobrir fila vazia, pedido aprovado, pedido indisponível e substituição após seleção. O número de agradecimentos sem pedido associado deve ser zero.

**Pontos do código.** [Registro as-run](../backend/app/live/as_run.py) · [Rotas e seleção ao vivo](../backend/app/live/router.py) · [Contexto da locução](../backend/app/live/contexto.py) · [Motor do player](../frontend-painel/hooks/useLiveEngine.ts)

## Fase 2 — Preparação e programação

### 2. Validar o catálogo e as reservas antes do ar

- Começar pelas faixas do piloto e depois cobrir o repertório aprovado e a reserva de 596 obras. Registrar a identidade da obra separadamente da versão de áudio. Revisar duplicidades como “I Want You Back”, associado a NSYNC e *NSYNC.
- Conferir versão de estúdio ou edição de rádio, duração, disponibilidade no player e alternativa equivalente. Associar versões por título e artista canônicos. Guardar o ano de lançamento original à parte do ano de upload ou remaster.
- Ter uma ou mais reservas prontas para cada janela musical. Antes da estreia, carregar as versões no player usado pela emissora. Preparar pontos de corte e de entrada do vocal a partir de áudio disponível por fonte autorizada. Quando o início vocal estiver desconhecido, fazer a transição com música direta ou separar a locução da faixa.

**Aceite.** Reproduzir os casos de vídeo indisponível e análise de introdução indisponível. O player usa uma reserva compatível e o anúncio segue a identidade da faixa real. As linhas do piloto têm versão, duração e reserva antes de entrar na grade.

### 5. Normalizar números antes da síntese

- Prever conversão determinística de anos, décadas, horários, frequência e temperaturas. Aplicar a verificação de fatos antes da conversão e usar o glossário para nomes como U2. Reutilizar a normalização no caminho principal e no de reescrita.
- Medir reescritas motivadas por algarismos e casos em que uma frase com fato verificado é removida. Preservar os filtros contra datas, créditos e histórias sem fonte.

**Aceite.** “Lançada em 1988”, quando verificável, chega ao TTS com o ano por extenso. Fatos sem fonte continuam fora da fala. A escuta confirma a pronúncia de nomes, da frequência e dos horários.

### 6. Pilotar um relógio musical por hora

- Usar o relógio já disponível no Locufy para distribuir quatro sequências de cerca de 10 a 12 minutos por hora. O tempo restante comporta IDs, transições, janelas da emissora e até duas oportunidades de participação por hora.
- Começar com uma meta editorial de 8 a 10 entradas de locutor por hora, incluindo os comentários e as chamadas ao ouvinte. Medir vinhetas e sínteses separadamente. Os anúncios podem apresentar duas faixas em uma entrada quando ambas estiverem programadas e validadas.
- Usar a duração disponível para escolher a última faixa antes de uma passagem fixa. Prever faixas de comprimentos diferentes, identificação curta e cama instrumental de reserva quando houver sobra. Ajustar o relógio com base na duração final do áudio.

**Aceite.** Simular duas horas de operação e testar atraso, mudança de versão e indisponibilidade perto das 14h. A grade mantém as passagens obrigatórias dentro da tolerância configurada. Um exemplo de operação com relógios e categorias é o GSelector. [RCS GSelector](https://www.rcsworks.com/gselector/)

### 7. Classificar as faixas para montar a sequência

- Marcar década, gênero, idioma, origem nacional ou internacional, energia e papel na sequência. Priorizar o tempo de descanso dentro da categoria e manter o intervalo de 45 minutos por artista. Usar a mesma identidade para aliases e aplicar a separação a colaborações quando o crédito e o formato justificarem.
- Usar como ponto de partida 56% de anos 80, 24% de anos 90, 16% de anos 70 e 4% de exceções. Mirar 35% a 40% de repertório nacional. Avaliar a distribuição em várias edições, porque uma única edição tem poucas faixas para distinguir percentuais próximos.
- Testar abertura animada com uma faixa como “Dancin’ Days”, guardar “Greatest Love of All” para uma desaceleração e reservar um encerramento com energia próxima de “Eva” ou “Walk of Life”. Catalogar “Epitáfio”, de 2001, como exceção editorial.

**Aceite.** O relatório mostra a distribuição e sinaliza separação de artista, faixa fora do recorte e desvio da categoria planejada. A escuta confirma que as transições e a energia dos extremos da edição combinam com a proposta.

### 8. Variar entradas e vinhetas

- Alternar apresentação da próxima faixa, comentário do que tocou, identificação, participação e música direta. Fazer uma intervenção com uma ideia clara. Usar referências locais quando acrescentam algo ao momento.
- Passar a expressão dominante e os bordões recentes pelo controle de repetição. Testar um limite de duas ocorrências por hora por bordão e preparar seis vinhetas variadas com a mesma identidade da Guabiruba FM.

**Aceite.** Comparar o uso de “depois”, “almoço” e dos bordões por entrada em duas edições. A gravação permite avaliar clareza sobre a trilha, pronúncia, retomadas, presença da marca e ritmo.

**Pontos do código.** [Catálogo de músicas](../backend/app/live/song_service.py) · [Formato musical com curadoria](../backend/app/live/musical_curado.py) · [Relógio da hora](../backend/app/live/relogio.py) · [Simulador](../backend/scripts/simular_hora.py) · [Operação e gravação do Flashback](flashback.md)

## Fase 3 — Conciliação e comparação de voz

### 9. Conciliar o custo de cada edição

- Começar na fase 1, para estabelecer a linha de base do piloto. Associar uso a edição e bloco quando a chamada tiver essa origem. Classificar as chamadas de preparação antecipada, reescrita e tarefas de fundo para que a soma possa ser reproduzida.
- Registrar tokens de entrada, saída, escrita e leitura de cache, unidades de voz e o identificador de requisição quando disponível. Guardar a origem da quantidade de voz, como cabeçalho do provedor, caracteres enviados ou agregação. Marcar como pendentes os timeouts sem unidades retornadas.
- Manter custo do provedor e preço ao cliente em campos separados. Contas isentas devem ter custo visível com cobrança zero. Confirmar o preço do v4 pelo contrato ou pela fatura antes de publicar a nova vigência. Alinhar código, tarifa publicada e relatório e retirar do script a referência fixa de R$ 8,35/h.

**Aceite.** Uma edição fecha por componente e por total com base nas unidades medidas. Um uso isento aparece como custo absorvido. Uma nova tarifa respeita os registros já calculados com outra vigência. Cache, preparo descartado e timeouts ficam visíveis no relatório.

### 10. Comparar Eleven v4 e v4 Turbo

- Gerar amostras comparáveis da mesma voz e dos mesmos textos em v4 e v4 Turbo. Incluir IDs, retomadas e chamadas simples, com nomes estrangeiros, frequência e trilha. Manter v4 em abertura, comentários e encerramento no piloto.
- Fazer escuta cega de clareza, pronúncia, interpretação e consistência. Medir latência, unidades cobradas e necessidade de regravação por peça. Rodar a comparação depois de medir o ganho do relógio e da redução de falas.

**Aceite.** Testar Turbo no piloto somente para as categorias cuja avaliação auditiva seja equivalente ou melhor. Confirmar economia líquida por edição, contando regravações, e verificar se a síntese continua pronta no tempo do player.

**Pontos do código.** [Medição por operação](../backend/app/billing/consumo_ia.py) · [Síntese e unidades de voz](../backend/app/tts/client.py) · [Relatório de custos](../backend/scripts/custo_log.py)

## Validação do piloto e decisão de continuidade

1. Rodar a simulação com dublês para conferir o relógio, o encaixe das faixas e a consistência do roteiro. Exercitar no player a troca de música, a confirmação tardia, o cancelamento de preparo e a apresentação sem pedido. Usar esses resultados para aprovar a configuração piloto.
2. Comparar uma edição de duas horas do programa com a linha de base. Guardar o as-run com as versões efetivas, a gravação da saída e o extrato de consumo da mesma janela. Contar intervenções ao ar, sínteses pagas, repetições, falhas e duração entre passagens.
3. Considerar o piloto aprovado quando houver zero agradecimentos sem pedido e zero anúncios divergentes sem tratamento, todas as substituições tiverem registro, a passagem das 14h cair na tolerância configurada e o custo puder ser conciliado. A escuta determina se a cadência e a identidade musical estão adequadas.
4. Se houver regressão de continuidade, restaurar o relógio e a configuração de voz anteriores para a próxima edição e usar os registros para refazer o ensaio. Manter o piloto no Flashback até repetir a aprovação em mais uma edição.

O [plano anterior de redução de custo](plano-reducao-custo-flashback.md) guarda as premissas e medições de novembro. Para avaliar este piloto, usar a linha de base de 2 de dezembro acima.
