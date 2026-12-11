# Auditoria do Flashback do Meio-Dia — edição de 10/12/2026

Análise realizada em 11/12/2026. Horários em America/Sao_Paulo. Programa 3, ocorrência `3:2026-12-10`, conta 1.

## Conclusão

A edição terminou sem falhas de reprodução registradas. A programação comercial, porém, não está configurada: não existem patrocinadores na conta, eventos de intervalo no relógio, nem vinhetas classificadas como ida ou volta de intervalo. As vinhetas de identificação tocaram; o problema observado envolve seleção, distribuição e falta de configuração comercial, não uma falha geral do player.

Os textos não são cópias, mas repetem uma fórmula de redação. A síntese usa uma única voz, com alguma variação de direção. A seleção musical funciona, porém contém erro de ano e desrespeita o intervalo real entre artistas em um caso. A margem calculada é positiva numa simulação de conta pagante; esta conta é isenta e não gera receita de consumo.

## Evidências e limites

- Produção: backend e frontend no commit `2eaccd32d1b680d1405dd58343138c04c1ac66b8`, saudáveis durante a consulta. Repositório local no commit `7834426ceb0950c6c787452242298761bba63ac6`.
- Consultas somente leitura ao PostgreSQL: blocos, as-run, configuração, biblioteca, vínculos, histórico musical e consumo. Logs do backend entre 11h45 e 14h15 de 10/12. Comparação textual com 08 e 09/12.
- O relatório existente foi executado em produção: `python -m app.live.relatorio_edicao --programa-id 3 --data 2026-12-10`.
- Custos externos são estimativas pelas tarifas configuradas. Não houve acesso às faturas dos fornecedores, impostos, infraestrutura ou custos de pagamento.
- Não existe gravação em `gravacoes_programa`. Não foi feita escuta da transmissão. Timbre, naturalidade, pronúncia, volume e qualidade acústica das transições continuam sem validação auditiva.
- A configuração consultada é a atual. Não há snapshot completo da configuração no início desta edição; logs e eventos corroboram o comportamento descrito.
- Nenhuma configuração, cobrança ou aplicação foi alterada em produção. Nenhuma geração paga foi iniciada.

## O que foi ao ar

| Medida | Resultado |
| --- | --- |
| Primeiro início / último fim de bloco | 12h00min19s / 13h59min47s |
| Blocos | 51 concluídos; 51 eventos as-run confirmados |
| Música / locução / vinheta em bloco próprio | 30 / 16 / 5 |
| Locução | 12 comentários, 2 chamadas, 1 retomada, 1 encerramento; aproximadamente 413 s |
| Falhas de faixa / substitutas / anúncios divergentes | 0 / 0 / 0 |
| Pedidos de ouvintes | 0; houve 2 convites, sem agradecimento a participante inventado detectado |
| Vinhetas confirmadas por ID | 31, 32, 33, 35 e 36 |
| Vinheta de encerramento | Arquivo 17 solicitado com HTTP 200; não possui confirmação própria de execução |

O relatório atual apresenta `vinhetas_distintas: 0`, apesar dos cinco IDs confirmados. Ele conta textos distintos e ignora vinhetas de arquivo sem texto. Zero, neste caso, é erro de medição.

## Vinhetas e comerciais: causas

### A programação comercial não existe neste espelho

A conta não tem registros em `patrocinadores`. A estrutura não contém `patrocinador:<id>`. O relógio tem 20 eventos por hora, mas nenhum do tipo `intervalo`. A biblioteca também não tem peças com papel `ida_intervalo` ou `volta_intervalo`.

O caminho comercial em `app/live/router.py::_pecas_do_relogio` carrega patrocinadores ativos citados na estrutura. Em `app/live/relogio.py::_transformar`, um intervalo sem patrocinadores vira música. Portanto, apenas carregar arquivos na biblioteca não cria um break comercial. Neste programa, faltam tanto os spots quanto as janelas comerciais e suas vinhetas de ligação.

Uma peça de identidade da rádio também não substitui um spot. É necessário conferir quais arquivos o operador considera propaganda e classificá-los pela função editorial correspondente. Os 30 arquivos ativos elegíveis do programa foram lidos no storage S3, sem arquivos ausentes na consulta. Isso afasta indisponibilidade atual dos arquivos como explicação geral; não substitui uma escuta.

### O relógio e a lista de blocos mostram representações diferentes

`estrutura_blocos` contém várias vinhetas concretas, inclusive consecutivas. Com `relogio_hora` ativo, a execução segue as etapas do relógio e o pool por papel; ela não percorre essa lista literalmente. Alterar a posição visual de um arquivo na lista pode não alterar sua posição no ar.

O pool elegível contém 27 passagens ativas: 26 vinculadas manualmente e a peça 16 do próprio programa. Existem quatro oportunidades regulares de identificação em duas horas. Na edição de 10/12, tocaram as quatro primeiras peças vinculadas: 32, 33, 35 e 36.

O commit local `7834426` corrige o reinício do rodízio a cada edição. Ele ainda não está implantado. A correção deve ser validada antes da publicação: seu deslocamento depende da data e do número de etapas, não de um cursor persistente de execuções confirmadas.

### A abertura do locutor foi suprimida

A vinheta 31 ocupa aproximadamente 20 s de uma etapa de abertura de 40 s. O formato exige ao menos 25 s de fala de abertura. Restam 20 s; a fala não cabe. O log confirma `relogio_etapa_pulada chave=0:0 tipo=abertura motivo=sem_espaco`.

Em 10/12, houve uma vinheta genérica da rádio e depois música, sem bloco de abertura do apresentador. É necessário reservar tempo conjunto para vinheta e locutor ou selecionar uma abertura mais curta.

### A posição observada não equivale à hora de geração

| Peça | Início real | Referência da identificação |
| --- | --- | --- |
| 31, abertura | 12h00min19s | Início do programa |
| 32, passagem | 12h18min27s | 12h18min35s |
| 33, passagem | 12h44min11s | 12h43min10s |
| 35, passagem | 13h17min26s | 13h18min35s |
| 36, passagem | 13h43min57s | 13h43min10s |

Essas etapas são ajustáveis, sem `hard_time`; desvios são compatíveis com acomodação das músicas. O as-run é criado antes da reprodução: seus horários de criação não servem como comprovação do instante em que o áudio tocou. Comerciais com compromisso de horário precisam de regra e tolerância próprias.

## Custos e margem

Foram recalculados os 94 lançamentos da janela usando unidades, câmbio e snapshot de tarifa de cada linha. Todos coincidem com `custo_bruto`, ao microrreal. Isso valida a aritmética interna, não a fatura do fornecedor.

| Componente | Atribuído diretamente ao programa | Sem programa, na mesma janela |
| --- | ---: | ---: |
| Texto e validações, pela tarifa publicada | R$ 2,539232 | R$ 0,396257 |
| Voz, pela base publicada de US$ 0,10 / mil caracteres | R$ 3,944050 | R$ 0 |
| Total da base do ledger | R$ 6,483282 | R$ 0,396257 |
| Estimativa de fornecedor pelo log | R$ 5,694475 | R$ 0,396248 |
| Preço simulado para cliente comum | R$ 12,966564 | Não atribuído automaticamente ao programa |
| Preço efetivamente lançado nesta conta | R$ 0 | R$ 0 |

O custo total estimado de toda a janela é R$ 6,090722. A parcela sem programa é trabalho de roteiros automáticos, não custo diretamente comprovado desta edição. Custos anteriores de preparação e produção das vinhetas não foram amortizados nestes números.

A voz teve 16 chamadas e 7.171 caracteres. O log estima US$ 0,08 por mil caracteres: US$ 0,573680, ou R$ 3,155240. O ledger usa US$ 0,10 como base comercial. Essa separação é intencional em `settings.ia_custo_tts` e `settings.ia_tarifas_tts`, mas o nome `custo_bruto` induz a interpretar referência comercial como custo efetivo.

A tarifa aplica acréscimo de 100% sobre a base, com câmbio de R$ 5,50/US$. Dobrar o custo corresponde a margem de 50% sobre receita, antes de outros custos. Usando a estimativa menor de voz do log, a margem bruta simulada desta edição fica em 56,08%. Depois da reserva interna registrada, aproximadamente R$ 0,9725, fica em 48,58%, antes de impostos, infraestrutura, taxas e preparação.

Não há margem realizada de consumo nesta conta: `cobranca_isenta=true`, plano `flex`, status `trial`. O preço zero é o comportamento esperado da isenção. Os 3.156 créditos informados pelo cabeçalho da ElevenLabs não equivalem aos 7.171 caracteres e não demonstram, sozinhos, o valor em dinheiro. A [documentação da ElevenLabs](https://elevenlabs.io/docs/help-center/account/general/have-characters-changed) distingue a unidade de crédito; o custo contratado ainda precisa ser conciliado com a fatura.

Há também duas chamadas Haiku com timeout e custo registrado zero. Zero registrado não prova ausência de cobrança externa. O consumo precisa manter estado de conciliação pendente para chamadas cujo resultado financeiro é desconhecido.

## Texto e voz

Os 16 textos da edição são diferentes entre si. Nenhum deles é cópia integral das locuções de 08 ou 09/12, excluídas as vinhetas fixas. Há variedade literal, mas pouca variedade de construção:

- 12 de 16 entradas começam com “Esse” ou “Essa”, desconsiderando tags.
- As tags registradas são 11 `[calm]`, 4 `[excited]` e uma fala sem tag inicial. Isso indica direção textual, não comprova variação acústica.
- A redação repete refrão que gruda, memória, cantar junto e rotina de almoço. “Depois” e “almoço” aparecem em quatro falas cada, conforme o relatório existente.
- Houve 20 chamadas Sonnet para 16 falas, com quatro ciclos de revisão registrados. Os gatilhos incluem duração mínima, dado sem fonte, referência musical e promessa sem evento; não se deve remover essas validações apenas para economizar.
- O Sonnet gravou 95.130 tokens de cache e leu 40.770. Existem oportunidades de medir reutilização e validade do cache, sem assumir economia antes de reproduzir a sequência de requisições.

As 16 sínteses responderam HTTP 200 e usaram a mesma voz configurada para Rick Vallejo. As durações medidas variaram de 19,2 a 34,72 s. Manter a identidade do apresentador é coerente; alternar vozes arbitrariamente não resolveria a repetição editorial.

O caminho recomendado é variar função e estrutura das entradas: reação à faixa, curiosidade com fonte, contexto local, ponte musical, serviço e participação real. A voz deve receber direção adequada a cada função. Vozes alternativas para comerciais só devem entrar com associação editorial explícita.

## Música e passagens

As 30 faixas tiveram reprodução concluída, sem substitutas. Não há uso de geração musical por IA no ledger desta janela. O fluxo observado seleciona e reproduz músicas existentes. Trilhas de vinhetas já prontas e eventual produção anterior não são geração musical desta edição.

Há falhas de curadoria e de observabilidade:

1. **Ano incorreto:** `classificacao_repertorio.csv` registra “Epitáfio” como 1997. A obra pertence ao álbum de 2001, confirmado pelo [produtor Jack Endino](https://www.endino.com/titas/melhorbanda.html). Por isso, a faixa entrou num programa de anos 70–90 e o relatório não acusou desvio. Corrigindo apenas esse registro, a distribuição passa de 16/9/5 para 16 faixas dos anos 80, 8 dos anos 90, 5 dos anos 70 e 1 dos anos 2000.
2. **Separação de artista:** Men at Work apareceu às 12h21min58s e 13h04min05s: aproximadamente 42min07s entre inícios, abaixo dos 45 min configurados. O histórico usado na seleção foi registrado às 12h13min48s e 13h00min08s, cerca de 46min19s entre preparos. A regra consulta preparo com `now()`, não o horário real ou previsto de execução. A antecipação da fila explica a divergência observada.
3. **Dependência durante o ar:** a janela tem 65 avisos de busca sem resultado, bloqueios anti-bot e duas ocorrências de reserva musical indisponível. Não houve falha final de faixa, mas a preparação continua dependendo de serviços externos durante a transmissão.
4. **Transições sem medida:** as 30 tentativas estão sem `tipo_final` e `fim_planejado_s`. Nenhum silêncio ou nome de cama foi registrado. Houve resposta HTTP 200 para a busca de música de fundo, mas isso não comprova qual cama tocou. Não é possível aprovar cortes, silêncio ou mistura pela ausência de erros.
5. **Encerramento sem comprovação completa:** o arquivo 17 foi servido após o bloco 543. A confirmação do bloco acontece antes dessa vinheta, portanto o as-run não comprova sua reprodução final.

## Plano de melhoria, em ordem de execução

| Ordem | Entrega | Critério de aceite |
| --- | --- | --- |
| P0.1 | Definir os spots reais, cadastrar patrocinadores ativos, vincular ao programa e classificar ida/volta | Prévia mostra todos os arquivos, papéis e durações; nenhuma peça comercial depende de inferência pelo nome |
| P0.2 | Criar janelas comerciais no relógio, com duração pela soma real das peças | Simulação executa ida, spots e volta na ordem; janela vazia aparece ao operador; compromissos de horário têm tolerância explícita |
| P0.3 | Corrigir a abertura e unificar a prévia da grade com o relógio executado | Vinheta e apresentação cabem no orçamento; prévia e execução escolhem os mesmos itens, inclusive com peças de 12 e 20 s |
| P0.4 | Validar e publicar a correção de rodízio já existente | Simular pelo menos duas semanas úteis, pools de tamanhos distintos, dias sem edição e reinícios; medir cobertura antes de declarar que todo pool gira |
| P0.5 | Corrigir “Epitáfio” e aplicar filtro de período sobre dados verificados | Nenhuma obra fora de 1970–1999 no Flashback; exceção editorial, se houver, precisa ser explícita |
| P1.1 | Aplicar separação de artista pelo horário previsto e confirmado de reprodução | Nenhum artista volta antes de 45 min entre inícios, inclusive com antecipação e substituição de faixas |
| P1.2 | Contabilizar vinhetas por ID e registrar encerramento e comerciais como execuções próprias | Cada peça tem início, fim, resultado e ID; o relatório reconhece as cinco vinhetas já confirmadas e distingue entrega de execução |
| P1.3 | Separar base comercial, custo estimado de fornecedor, reserva e receita no relatório | Reproduzir os valores desta auditoria; isenção mostra custo absorvido; chamadas sem resposta ficam pendentes de conciliação |
| P1.4 | Propagar programa e ocorrência nos trabalhos de preparação | Novas operações do programa não ficam com `programa_id=null`; preparo anterior e amortização aparecem separados |
| P1.5 | Variar composição editorial com memória entre edições | Corpus de três edições sem cópias integrais; meta inicial de no máximo 25% das falas com a mesma fórmula de abertura e três funções editoriais por hora |
| P2.1 | Preparar catálogo, metadados e reservas antes do ar | Toda faixa escalada tem identidade, período e disponibilidade validados; indisponibilidade tem reserva pronta e aviso visível |
| P2.2 | Registrar cama, silêncio e tipo de final; capturar gravação de avaliação | Medidas preenchidas, sem confundir ausência com zero; escuta de começo, break, transições e encerramento registrada |
| P2.3 | Otimizar revisões e cache após medir os gatilhos | Comparação com corpus fixo mantém validações de fonte e promessa; relatório mostra custo por fala aprovada e por operação descartada |

Como proposta de grade comercial, reservar inicialmente uma janela por hora, após uma sequência musical. O minuto e a duração devem refletir os compromissos e spots reais. Não cabe fixar breaks de duração inventada enquanto não existem comerciais cadastrados.

## Validação antes de publicar

1. Reproduzir localmente a configuração desta edição, incluindo pool e durações; testar abertura, rodízio e comerciais com dublês, sem chamadas pagas.
2. Conferir a grade completa de duas horas: horário previsto, arquivo escolhido, papel, orçamento, motivo de substituição e ausência de peças obrigatórias.
3. Exercitar conta pagante e isenta com os mesmos consumos, sem cobrança real; conferir teto, falhas, reserva e idempotência.
4. Conferir o catálogo executado, datas e intervalo de artistas usando horários de reprodução, não de geração.
5. Acompanhar uma edição completa e confrontar a gravação com o as-run e o consumo. Somente então aprovar naturalidade, níveis, transições e margem conciliada.

Validação local concluída: **39 testes passaram em 36,37 s**, nos arquivos `test_simulacao_flashback_piloto.py`, `test_consumo_flex.py` e `test_relatorio_edicao.py`. Esses testes exercitam simulação, rodízio, precificação, isenção e relatório. Não comprovam implantação da correção local ou qualidade acústica.

Os dados resumidos estão em [2026-12-11-auditoria-flashback-evidencias.json](2026-12-11-auditoria-flashback-evidencias.json). Logs brutos e dados completos de produção não foram adicionados ao repositório.
