# Instagram da Locufy: legendas e roteiro de publicação

Peças em `marketing/instagram/out/` (geradas por `cd marketing/tools && node instagram.mjs`).
Feed em 1080x1350 (4:5). Stories em 1080x1920. Texto alternativo de cada imagem em `out/checagem.json` (campo `alt`).

Todos os números e promessas foram conferidos com https://locufybr.com em 25/11/2026.
Se o site mudar preço ou texto, rode o script de novo: a checagem compara os valores com `landing-page/index.html`.

## Ordem sugerida (duas semanas)

| Dia | Feed | Stories |
| --- | --- | --- |
| 1 | Carrossel A · Como funciona | Stories 1 · Mais uma voz (com enquete) |
| 3 | Post P1 · Biblioteca de áudio | Stories 2 · Por dentro do painel |
| 5 | Carrossel B · Quanto custa | Stories 3 · Teste do preço |
| 8 | Carrossel C · 5 perguntas | Compartilhar o carrossel C nos stories |
| 10 | Post P2 · Inteligência artificial. Essência de rádio. | Resultado da enquete do dia 1, se fizer sentido |

Os três carrosséis primeiro formam a grade do perfil em `out/grade-perfil.png`.

## Antes de publicar

- O link da bio deve levar a https://locufybr.com/#ouvir.
- As amostras de "Ouça antes" no site foram regravadas em v4 em 01/12/2026 (Paulo e Yasmin, `scripts/gerar_demo_landing.py`); falta só a escuta humana.
- **Preço atualizado em 01/12/2026:** o Locufy Flex não tem mensalidade e o locutor é um só; o preço é por tipo de programa, de ≈ R$ 3,66 a
  R$ 22,45 por hora (≈ R$ 11,08 no musical com locutor), medido com LLM real (`docs/analises/2026-12-01-custo-por-tipo-de-programa.md`). Artes e
  legendas de A6, B1, B2, B3, B6, S1-4, S3-1, S3-2 e T02-4 já seguem isso. **Posts já agendados na Meta com a arte antiga precisam ser trocados.** O
  reel V8 ainda tem a fala gravada com o preço e a mensalidade antigos: regravar antes de publicar.
- Nada de `grátis` ou `sem cartão` nas respostas e comentários: o cadastro exige o Locufy Flex com cartão.

---

## Carrossel A · Como funciona (A1 a A6)

**Legenda**

Do nome da voz ao programa no ar, em quatro passos no painel da Locufy.

1. Identidade: nome, voz do catálogo e personalidade em texto livre.
2. Grade: dias, horários e o radialista de cada programa.
3. WhatsApp: conexão por QR code, com um número da rádio para todos os radialistas.
4. Ao vivo: o painel toca os blocos e as falas no computador, e você encaminha o áudio para a transmissão da rádio.

Quer ouvir antes de decidir? As amostras de locução estão no site, sem criar conta. Link na bio.

Locufy Flex: sem mensalidade, você paga só o uso de IA.

Telas com dados demonstrativos. Rádio e ouvintes fictícios.

#radio #radialista #locutor #inteligenciaartificial #radiofm

**Comentário fixado (opcional):** Qual desses passos você quer ver em vídeo primeiro?

---

## Carrossel B · Quanto custa (B1 a B6)

**Legenda**

Quanto custa uma hora de programa com IA? Por estimativa, de R$ 3,66 a R$ 22,45 por hora no ar, conforme o tipo de programa:
quanto mais fala, maior o uso. Um programa musical com locutor sai por volta de R$ 11 por hora.

O Locufy Flex não tem mensalidade: você paga só o uso de IA, cobrado no fim do ciclo. Música e áudio pronto
não geram cobrança. Você define um limite financeiro para o mês e acompanha cada uso no extrato do painel.

Simule a sua conta no site, com as horas de programa por dia e os dias por semana da sua rádio. Link na bio.

Estimativa medida em uma hora de programa com o locutor Locufy, tarifas de referência de dezembro de 2026.
No painel, o preço por hora de cada tipo de programa aparece antes de você começar.

Salve para consultar quando for montar o orçamento.

#radio #radialista #locutor #inteligenciaartificial #radiofm

---

## Carrossel C · 5 perguntas (C1 a C7)

**Legenda**

5 perguntas que aparecem antes de colocar IA na rádio, com as respostas curtas:

1. Eu controlo o que o radialista fala? Você define personalidade, tom, horários e os temas permitidos e proibidos de
   cada programa. Como o conteúdo é gerado por IA, mantenha a supervisão editorial da rádio.
2. Posso escolher a voz? Sim, pelo catálogo. Também dá para clonar uma voz, desde que você tenha autorização para usá-la.
3. Dá para usar o WhatsApp que a rádio já tem? Sim, por QR code. Não há franquia de mensagens.
4. Preciso saber programar? Não. Tudo acontece pelo painel.
5. Posso ouvir antes de contratar? Sim, as amostras estão no site, sem criar conta.

Ficou outra dúvida? Mande no direct ou fale com a equipe pelo WhatsApp do site.

#radio #radialista #locutor #inteligenciaartificial #radiofm

---

## Post P1 · Biblioteca de áudio

**Legenda**

Aberturas, assinaturas, passagens e spots organizados por categoria, com nome e duração à vista. Use os áudios na grade
ou solte durante a operação ao vivo, sem procurar arquivo por arquivo. A biblioteca é compartilhada entre todos os
radialistas da rádio.

Tela com dados demonstrativos. Rádio fictícia.

#radio #radiofm #vinhetas #radialista #locutor

---

## Post P2 · Inteligência artificial. Essência de rádio.

**Legenda**

A voz, a grade e as regras são da sua rádio. A Locufy reúne radialistas com IA, programação, biblioteca de áudio e
atendimento de ouvintes pelo WhatsApp em um só painel.

Conheça pelo link na bio.

#radio #radialista #locutor #inteligenciaartificial #radiofm

---

## Stories 1 · Mais uma voz (S1-1 a S1-4)

| Peça | Figurinha | Como preencher |
| --- | --- | --- |
| S1-1 | nenhuma | |
| S1-2 | nenhuma | |
| S1-3 | Enquete | Pergunta já está na arte. Opções: `Madrugada`, `Manhã`, `Tarde`, `Fim de semana`. Centralize na faixa vazia. |
| S1-4 | Link | `https://locufybr.com/#ouvir`, texto do botão `Ouvir amostras`. Centralize na faixa vazia abaixo do texto. |

## Stories 2 · Por dentro do painel (S2-1 a S2-4)

| Peça | Figurinha | Como preencher |
| --- | --- | --- |
| S2-1 a S2-3 | nenhuma | |
| S2-4 | Link | `https://locufybr.com/#demonstracao`, texto do botão `Ver demonstração`. |

## Stories 3 · Teste do preço (S3-1 e S3-2)

| Peça | Figurinha | Como preencher |
| --- | --- | --- |
| S3-1 | Teste (quiz) | Pergunta: uma hora de programa musical com locutor. Opções: `Cerca de R$ 11` (correta), `Uns R$ 50`, `Mais de R$ 200`. Por estimativa, de R$ 3,66 (pouca fala) a R$ 22,45 (muita conversa) por hora. |
| S3-2 | Link | `https://locufybr.com/#simulador`, texto do botão `Simular minha conta`. |

---

# Posts de tendência (fim de 2026)

Base: pesquisa em `reports/Tendências Instagram rádio fim de 2026.md` (notas em `research_notes/`).
Peças em `out/tendencias/<id>/`. Prancha em `out/prancha-tendencias.png`.

Regras da série:

- Legenda pede envio e salvamento ("mande para quem..."), porque envio por alcance pesa na distribuição para quem não segue.
- Publicar à noite (18h às 24h concentra o uso no Brasil), 2 a 3 posts por semana.
- Mesmas 5 hashtags. Nenhuma pessoa gerada por IA nas peças.

Conferir na semana da publicação:

- T10 e T11: situação do PL 2338/2023 na página da comissão especial da Câmara. Se mudou, atualizar o slide e a legenda.
- T14: se a Crowley ou a ConectMix publicarem o ranking anual de 2026, trocar "1º semestre" pelos números do ano.
- T01 e T02 vencem nesta semana. Se não saírem até 27/11 (T02) e 30/11 (T01), pular.

| Post | Quando | Peças |
| --- | --- | --- |
| T02 · Black Friday | qui 26/11 | 4 |
| T01 · NÃOvembro | até seg 30/11 | 1 |
| T03 · Plantão de fim de ano | seg 30/11 | 5 |
| T05 · 5 especiais de fim de ano | sex 04/12 | 7 |
| T09 · Mais ouvido do que pago | seg 14/12 | 4 |
| T10 · IA no rádio: mito ou verdade | qua 16/12 | 6 |
| T11 · Diga ao ouvinte que é IA | sex 18/12 | 5 |
| T12 · Querido Papai Noel | seg 21/12 | 1 |
| T13 · POV 24/12 | qua 23/12 | 1 |
| T14 · 2026 no rádio em 6 números | seg 28/12 | 5 |

## T01 · NÃOvembro

NÃOvembro na rádio: não à madrugada sem voz, não à vinheta repetida o ano inteiro, não ao WhatsApp sem resposta no
meio do programa, não ao feriado com buraco na escala.

Dezembro chega com dois feriadões seguidos. Se a escala da sua rádio ainda está em aberto, a hora de decidir é agora.

Qual desses "não" a sua rádio diz primeiro? Comenta aqui.

#radio #radialista #locutor #inteligenciaartificial #radiofm

## T02 · Black Friday

Sexta, 27/11, é Black Friday. Para a rádio, é dia de anunciante no ar o dia inteiro.

O comercial do rádio segue forte: foram 5.982 anunciantes e 2,2 milhões de inserções no 1º semestre de 2026, segundo o
Audio Pulse 2026, do Ibope.

No painel da Locufy, spots e vinhetas ficam organizados por categoria, a grade aceita um programa especial só para a
sexta e o ouvinte participa pelo WhatsApp durante a programação.

Mande este post para quem cuida dos comerciais da rádio.

#radio #radialista #locutor #inteligenciaartificial #radiofm

## T03 · Plantão de fim de ano

24/12 e 31/12 caem numa quinta e não são feriado. 25/12 e 01/01 caem numa sexta e são feriado nacional. São dois
feriadões seguidos, e a escala da rádio se decide agora.

No carrossel: as datas e um checklist para a reunião de escala. Feriado trabalhado é pago em dobro ou compensado com
folga; confira a convenção coletiva do seu sindicato.

Com a Locufy, o radialista com IA entra nas faixas que você definir na grade. Para o ao vivo, o painel fica aberto e
ativo no computador da rádio.

Mande para quem monta a escala da rádio.

#radio #radialista #locutor #inteligenciaartificial #radiofm

## T05 · 5 especiais de fim de ano

5 especiais que as rádios brasileiras já fazem em dezembro: as 100 mais pedidas, a contagem do dia 31, a votação do
ouvinte, a mensagem de fim de ano e o Natal temático.

Qual vai ao ar na sua rádio este ano? No painel da Locufy, dá para criar um programa especial com tema e horário só para
o dia e receber os pedidos do ouvinte pelo WhatsApp.

Salve para montar a grade de dezembro.

Exemplos de rádios brasileiras em anos anteriores, segundo o Tudo Rádio.

#radio #radialista #locutor #programacao #radiofm

## T09 · Mais ouvido do que pago

O rádio chega a 77% das pessoas de 15 anos ou mais, com 3h38 de escuta por dia (Audio Pulse 2026, do Ibope, nas 13
regiões metropolitanas medidas). No mesmo ano, ficou com 3,4% da verba das agências no 1º semestre, ou R$ 475,7 milhões
(Cenp-Meios).

A audiência existe. Use os números na próxima conversa com anunciante.

Mande para quem vende o comercial da rádio.

#radio #radialista #locutor #publicidade #radiofm

## T10 · IA no rádio: mito ou verdade

Quatro frases sobre IA no rádio, conferidas com dados:

1. "Toda rádio já usa IA." Em parte: numa pesquisa com 19 emissoras, 7 usam de forma permanente e 7 estão testando
   (Revista da SET).
2. "IA no rádio é só para cortar custo." Mito: mais da metade das emissoras disse não planejar trocar funcionários por
   IA, e a Entravision contou que o DJ de IA da José FM custou mais que alguns apresentadores.
3. "O ouvinte rejeita IA." Depende: num estudo nos EUA, 33% veriam a rádio de forma menos favorável e 47% não mudariam
   de opinião. Não há dado equivalente no Brasil.
4. "A lei obriga a avisar o ouvinte." Ainda não: o Brasil não tem lei geral de IA em vigor, e o PL 2338/2023 está em
   análise na Câmara.

Na dúvida, avise o ouvinte. Salve e mande para a equipe.

#radio #radialista #locutor #inteligenciaartificial #radiofm

## T11 · Diga ao ouvinte que é IA

Uma rádio australiana manteve uma locutora de IA no ar por seis meses sem avisar, e a notícia virou a omissão. Em Los
Angeles, a José FM avisa o ouvinte que o co-apresentador é IA, ao lado de uma apresentadora humana, e levou o quadro
para outras cidades.

No Brasil, avisar ainda é escolha da rádio. É a que a gente recomenda: apresente o radialista com IA na abertura, diga
no perfil e no site e responda com clareza quando o ouvinte perguntar.

Mande para quem decide a programação.

#radio #radialista #locutor #inteligenciaartificial #radiofm

## T12 · Querido Papai Noel

Querido Papai Noel, a lista da rádio para 2027: madrugada com voz, vinheta nova no ar, feriado sem buraco na escala e
ouvinte respondido no WhatsApp.

Marque quem precisa ler esta carta.

#radio #radialista #locutor #natal #radiofm

## T13 · POV 24/12

POV: 24/12, 23h. A equipe está na ceia e a rádio continua no ar, com voz e com o ouvinte participando.

Com a Locufy, o radialista com IA cobre as faixas que você definir na grade. Para o ao vivo, o painel fica aberto e
ativo no computador da rádio.

#radio #radialista #locutor #natal #radiofm

## T14 · 2026 no rádio em 6 números

2026 no rádio, em 6 números:

- 77% das pessoas de 15 anos ou mais ouvem rádio (Audio Pulse 2026, 13 regiões metropolitanas);
- 3h38 de escuta por dia;
- 10 de 10 músicas do top 10 da Crowley foram sertanejas no 1º semestre;
- 67 das 100 mais tocadas na ConectMix, também sertanejas;
- 3,4% da verba das agências foi para o rádio no 1º semestre (Cenp-Meios);
- e o Dia Mundial do Rádio de 2026, que a UNESCO dedicou à inteligência artificial.

Qual número mais te surpreendeu? Salve e mande para a equipe da rádio.

#radio #radialista #locutor #retrospectiva #radiofm
