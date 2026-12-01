# Landing page Locufy

Site independente em HTML, CSS e JavaScript para **https://locufybr.com/**. Sem dependências de execução, conexão com backend ou alterações no painel. A pasta pode ser copiada para outro repositório.

## Executar

Requer Node.js 18 ou superior; não precisa instalar pacotes.

```sh
cd landing-page
npm run dev
```

Abra http://localhost:3010. Para outra porta: `PORT=3011 npm run dev`.

## Build e publicação

```sh
npm run build
```

Publique o conteúdo de `dist/` em uma hospedagem estática, na raiz de https://locufybr.com/. O servidor Node é uma prévia local. Para conferir o build: `SERVE_DIST=1 PORT=3011 npm run dev`.

- `config.js`: destino do painel (`https://app.locufybr.com`). Se alterar, atualize também os links de fallback no HTML.
- `index.html`: título, descrição, canonical, Open Graph, Twitter Cards e JSON-LD estáticos, disponíveis sem JavaScript.
- `robots.txt` e `sitemap.xml`: rastreamento e URLs canônicas de página/imagens.
- Ao mudar o domínio da landing, atualize todas as ocorrências de `https://locufybr.com/` no HTML e nesses dois arquivos. O domínio do painel é independente.
- Configure HTTPS e redirecionamentos de HTTP, www e `/index.html` para a URL canônica na hospedagem. Ambientes públicos de prévia devem receber `X-Robots-Tag: noindex` pela hospedagem.
- Após publicar, verificar no Search Console e enviar o sitemap. A configuração local não comprova indexação ou desempenho em produção.

## Conteúdo e conversão

CTA principal: `/register` no painel ("Criar conta"). O cadastro tem três passos: dados de acesso, nome da rádio e pagamento com cartão (Stripe), que ativa o Locufy Flex. Não há conta grátis. Sem conta, só as amostras de voz (`#ouvir`) e os exemplos do simulador (`#simulador`). Recursos baseados no código e na central de ajuda.

Parâmetros UTM (`source`, `medium`, `campaign`, `content`, `term`) são preservados nos links de cadastro. Cliques emitem o evento local `locufy:conversion` com `detail.location` e `detail.destination`. Sem cookies, rastreadores ou integração de analytics; o painel precisa implementar armazenamento de atribuição para isso ser medido.

## Imagens e marca

- Logo horizontal branca e símbolo com gradiente vêm do kit oficial da marca, preservando a arte. As versões usadas estão incorporadas a `assets/` (o painel mantém só as logos horizontais em `frontend-painel/public/Logos/`).
- Hero e galeria: capturas novas do painel atual, com dados demonstrativos interceptados somente no navegador. Nenhuma conta real foi alterada.
- Quatro imagens com tratamento editorial: voz/personalidade, grade preenchida, biblioteca de vinhetas e transmissão ao vivo. Enquadramento frontal, texto legível e acabamento azul consistente. Detalhes e origem de cada uma em [design/README.md](design/README.md).
- Galeria ampliada em seções alternadas, com links diretos às imagens e diálogo acessível quando há JavaScript.
- WebP responsivo em 640, 960 e 1440 px, dimensões explícitas e carregamento tardio na galeria.
- Fontes, dados e prompts em [design/README.md](design/README.md). O diretório de design não é publicado no build.

## Movimento e microinterações

Hover com leve elevação em botões e imagens da galeria; ícone do FAQ e do diálogo de imagem com transição suave; botão flutuante do WhatsApp só com o ícone enquanto o hero está na tela (não cobre o card de áudio). Tudo em CSS/JS nativo, sem dependência nova. `prefers-reduced-motion: reduce` desativa animações e transições.

## SEO e validação

Skill aplicada: [seo-audit de Corey Haines](https://skills.sh/coreyhaines31/marketingskills/seo-audit), instalada em `.agents/skills/seo-audit/` no projeto principal. Consulte [SEO.md](SEO.md) para achados, implementação e pendências de produção.

Validação no Chromium: larguras 320, 375, 768, 1024 e 1440 px; ausência de transbordamento horizontal; imagens, ampliação, fechamento com Escape e retorno de foco; FAQ; UTMs; teclado; fallback sem JavaScript; JSON-LD renderizado; canonical; robots; sitemap XML e tipos de imagem. Build e sintaxe JavaScript verificados. As animações usam apenas `opacity`/`transform` (sem impacto em CLS) e não atrasam o carregamento do LCP do hero. Nenhuma conta foi criada e nenhum deploy foi realizado.

## Tema claro e escuro

Botão de sol/lua no cabeçalho, acessível por teclado. O tema inicial segue o sistema operacional; uma escolha manual é salva em `locufy-landing-theme`. A inicialização em `theme.js` acontece antes do CSS para evitar flash de tema. Alterações do sistema são acompanhadas enquanto não houver escolha manual; a preferência também é sincronizada entre abas. O botão funciona mesmo se o armazenamento estiver bloqueado.

O tema claro usa a logo azul oficial (`Logo_Locufy_Logotipo_Horizontal_02.png`), superfícies claras e contraste ajustado. Os prints preservam o tema do painel em que foram capturados. Sem JavaScript, a landing mantém o tema escuro e oculta o botão.

## Preço e contato comercial

Seção `#planos` com o **Locufy Flex**: sem mensalidade, só o uso de IA, limite financeiro mensal e extrato. Ao lado, a calculadora (`#simulador`) estima a conta por tipo de programa (quanto mais fala, maior o uso), horas de programa por dia, dias por semana e mensagens de ouvintes por mês, com um áudio de exemplo do locutor (`assets/combinacao-equilibrada_v4.mp3`, 96 kbps mono, `preload="none"`). Há um só plano de locução (Claude Sonnet 5.5 + ElevenLabs v4), sem escolha de modelo. Sem JavaScript fica a tabela estática de preço por hora.

Os valores são **gerados**, não editados à mão: `cd backend && PYTHONPATH=. .venv/bin/python scripts/gerar_precos_landing.py` reescreve `config.js` e os trechos marcados com `<!--preco:...-->` do `index.html` (tabela, hero e FAQ), pela mesma conta de `backend/app/billing/combinacoes.py` (perfis de programa medidos em simulação com LLM real, ver `docs/analises/2026-12-01-custo-por-tipo-de-programa.md`). Rode com `--conferir` para checar se estão em dia. Ao mudar tarifa, modelo ou perfil, rode o script e revise o texto ao redor.

Cor de ação (botões, links, ícones): azul `#3167e7`, a mesma do painel (ponto médio do degradê roxo→ciano do manual). O degradê continua nos fundos de hero, plano e CTA final.

Botões de WhatsApp incluem uma mensagem pronta; abrir o link não envia mensagem automaticamente. Contato flutuante oculto enquanto uma imagem está ampliada.

WhatsApp comercial confirmado: +55 (47) 99126-8815. Configure em `config.js` e atualize também os hrefs estáticos de `[data-whatsapp]` no HTML se o contato mudar.
