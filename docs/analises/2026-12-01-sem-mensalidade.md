# Sem mensalidade: Locufy Flex cobra só o uso de IA (01/12/2026)

## O que mudou
- Removida a mensalidade de R$ 69,90. O cliente paga apenas o uso de IA (tarifa × medição), no fim de cada ciclo.
- A assinatura Stripe continua (cartão salvo + fatura recorrente que recebe os invoice items de consumo), mas o Price
  passa a ser **BRL 0,00 mensal**. `criar_sessao_checkout` recusa qualquer outro valor.
- Adesão: fatura inicial de R$ 0 nasce paga, então **só o cartão salvo na assinatura ativa a conta** (SetupIntent;
  `fechamento.cartao_confirmado`). Gatilhos: `/billing/confirmar`, webhooks `setup_intent.succeeded` e
  `customer.subscription.updated`. `/billing/checkout` devolve `{client_secret, tipo}`; `tipo='setup'` usa
  `stripe.confirmSetup`, `client_secret` nulo (cartão salvo reutilizado) conclui sem Stripe.js.
- API: `mensalidade_brl` saiu de `/billing/status`, `/billing/consumo-ia` e `/billing/combinacoes`; `previsao_brl` = só consumo.
- Textos: painel (cadastro, Assinatura, ajuda, termos, privacidade, tour, aviso de assinatura), suporte (`suporte/contexto.py`),
  landing (preço, FAQ, JSON-LD `price: 0`, simulador sem mensalidade).

## Passos de produção (nada disso foi executado)
1. Stripe: criar Price recorrente mensal BRL 0,00 e trocar `STRIPE_PRICE_ID_FLEX` no `.env.backend` da OVH.
2. Stripe: incluir **`setup_intent.succeeded`** nos eventos do endpoint de webhook (além dos de `docs/plano-migracao-consumo.md`).
3. Assinaturas existentes: `scripts/migrar_assinaturas_sem_mensalidade.py` (dry-run por padrão; `--aplicar` com OK; sem proração).
4. Conferir em Stripe test mode: cadastro novo (SetupIntent aparece em `pending_setup_intent`?), cartão salvo reutilizado, 3DS.
5. Termos de Uso (seção 12) mudaram: avisar clientes conforme a regra de alteração dos termos.
6. Marketing já produzido (Instagram A6/B2/B3/S1-4/S3-2/T02-4, reel V8, legendas) ainda cita R$ 69,90 e combinações antigas: refazer antes de publicar.

## Economia
Sem a mensalidade, a receita é 2 × custo direto; sobra = 0,9 × 2C − 1,15 C − R$ 52 = 0,65 C − R$ 52 (`scripts/custo_log.py`).
Conta sem uso não paga nada e a base operacional deixa de ser coberta.

## Amostras de locução do site em v4
`backend/scripts/gerar_demo_landing.py` regravou abertura (Paulo), recado ao ouvinte (Yasmin Alves) e chamada da programação
(Paulo) em `eleven_v4` pelo mesmo caminho de síntese do produto. Conferido por Scribe v2: WER 2,3 % / 0 % / 0 %, sem tags
faladas. Escuta humana pendente (decidir voz por escuta).
