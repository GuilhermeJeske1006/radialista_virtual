# Flashback do Meio-Dia — edição de 07/12/2026 e plano único

## Evidência da edição

- Programa 3 da Guabiruba FM, das 12h às 14h (Brasília). A edição começou às 12h04 e terminou às 13h59, com 30 faixas concluídas, 17 falas novas e quatro execuções da mesma vinheta. Não houve falha de reprodução de faixa nem pedido de ouvinte confirmado.
- O retorno do player confirma **“Apesar de Você”**, de Chico Buarque, de 12h33min49s a 12h37min45s, e **“Aquele Abraço”**, de Gilberto Gil, de 13h23min37s a 13h27min34s. As duas são sambas. A primeira é identificada como samba em [estudo da UnB](https://repositorio.unb.br/bitstream/10482/33977/1/Livro%20Chico%20Buarque%20%2C%20sinal%20aberto%21.pdf); a segunda, como samba de 1969, em [Google Arts & Culture / Instituto Gilberto Gil](https://artsandculture.google.com/story/aAWByfW8mEB4PA?hl=pt).
- A lista curada do programa continha as duas obras. A classificação automática do catálogo marcava ambas de forma genérica como “MPB” ou “Brasileira”; por isso a escolha do Flashback não as rejeitava. “Mas Que Nada” (1963) também constava da reserva e ficava fora do recorte de 1970–1999.
- A música de fundo contínua é escolhida por busca no YouTube e seu título não é persistido no histórico da edição. A configuração do programa não fixa uma faixa e sorteava entre oito descrições de gênero; não havia validação rígida do resultado. Portanto, o relato de samba ao fundo é plausível, mas a gravação da cama efetivamente tocada em 07/12 não está disponível para confirmação. As vinhetas ativas têm trilha pop gerada por IA, segundo seus metadados.

## Economia da edição

| Medida | Valor | Leitura |
| --- | ---: | --- |
| Custo estimado dos provedores | R$ 5,32 em 2 h | Registrado na auditoria da edição; confirmar contra faturas. |
| Preço calculado para cliente comum | R$ 6,07/h; R$ 12,14 em 2 h | Projeção: a conta da rádio é isenta e faturou R$ 0. |
| Margem bruta projetada | R$ 6,82; 56,2% | Antes de tributos, processamento, infraestrutura e suporte. Não é lucro realizado. |
| Valor da proposta/estimativa | R$ 11,08/h; R$ 22,16 em 2 h | A tarifa calculada está R$ 5,01/h abaixo da proposta. |

A margem líquida real não é mensurável nesta edição isenta. A simulação mensal anterior indicou cerca de 20% de margem líquida sob suas premissas; isso não valida a margem da transmissão. É necessário conciliar os preços unitários de voz na fatura da ElevenLabs, custos de infraestrutura e a regra comercial antes de alterar a cobrança. O modelo de voz atual continua o mesmo.

## Ações executadas no código local

1. Limite de convites à participação sem pedidos, instruções editoriais para comentários, métricas de edição e registro do custo do provedor para conta isenta: commit local `2e1087d`.
2. Classificação de “Apesar de Você” e “Aquele Abraço” como samba. O seletor do perfil legado `flashback` agora exclui gêneros samba/pagode e obras com ano conhecido fora de 1970–1999, tanto na lista curada quanto na reserva e nos pedidos. Outros formatos musicais preservam sua curadoria própria.
3. A cama automática do Flashback agora busca **synthwave instrumental dos anos 80** e só aceita resultado identificado como synthwave e instrumental; rejeita títulos/canais com samba ou pagode. Se não houver resultado compatível, a locução segue sem cama. Uma escolha fixa com “samba” ou “pagode” no nome também é rejeitada.

## Validação e acompanhamento

- Testes automatizados cobrem o repertório, pedidos, seleção da cama e ativação da regra pelo endpoint: **236 passaram**. A verificação estática e `git diff --check` também passaram.
- Após publicação autorizada, conferir uma edição completa: nenhuma faixa fora do perfil, título e áudio da cama, continuidade do player, variedade das vinhetas e os indicadores de falas/custo. Guardar identificação da cama no as-run é a próxima melhoria de observabilidade para permitir auditoria futura.
- A classificação herdada do iTunes é incompleta e pode conter outros estilos inadequados sob rótulos amplos. Revisar manualmente as 596 obras brasileiras e internacionais por **estilo e década**, registrando a conferência no catálogo, antes de tratar a regra como garantia editorial absoluta.
- O código está apenas no repositório local. O push ao `master` aciona implantação automática e segue pendente de autorização explícita; a revisão automática bloqueou a tentativa anterior.
