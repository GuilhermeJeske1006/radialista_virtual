"use client";

import { useEffect, useState } from "react";
import { loadStripe, StripeElementsOptions } from "@stripe/stripe-js";
import { Elements, PaymentElement, useElements, useStripe } from "@stripe/react-stripe-js";
import Modal from "./Modal";
import { apiFetch, ApiError } from "../lib/api";
import { LocufySpin } from "./LocufyLogo";
import { Cartao, labelBandeira } from "../lib/planos";

const stripePromise = loadStripe(process.env.NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY || "");

// Elements roda o <PaymentElement> num iframe cross-origin, que nao enxerga var(--x) da
// nossa pagina -- precisa de valores literais resolvidos em runtime pra combinar com o
// tema (claro/escuro) ativo no momento em que o modal abre.
function resolverVariaveisDoTema() {
  const raiz = getComputedStyle(document.documentElement);
  const cor = (nome: string) => raiz.getPropertyValue(nome).trim();
  return {
    colorPrimary: cor("--color-acento-claro"),
    colorBackground: cor("--color-surface"),
    colorText: cor("--color-fg"),
    colorDanger: cor("--color-laranja"),
    borderRadius: "8px",
  };
}

// 'setup' = o Locufy Flex não tem mensalidade: a adesão só guarda o cartão (SetupIntent, nada é cobrado).
// 'payment' = PaymentIntent de uma fatura com valor.
type TipoSegredo = "setup" | "payment";

function Formulario({ onSuccess, returnUrl, rotuloBotao, tipo }: { onSuccess: () => void; returnUrl?: string; rotuloBotao: string; tipo: TipoSegredo }) {
  const stripe = useStripe();
  const elements = useElements();
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState("");

  async function pagar(e: React.FormEvent) {
    e.preventDefault();
    if (!stripe || !elements) return;
    setEnviando(true);
    setErro("");

    const opcoes = {
      elements,
      confirmParams: { return_url: returnUrl ? new URL(returnUrl, window.location.origin).href : window.location.href },
      redirect: "if_required" as const,
    };
    const { error, ...resto } = tipo === "setup" ? await stripe.confirmSetup(opcoes) : await stripe.confirmPayment(opcoes);
    const intent = "setupIntent" in resto ? resto.setupIntent : "paymentIntent" in resto ? resto.paymentIntent : undefined;

    if (error) {
      setErro(error.message || (tipo === "setup" ? "Erro ao salvar o cartão" : "Erro ao processar pagamento"));
      setEnviando(false);
      return;
    }
    if (intent && (intent.status === "succeeded" || intent.status === "processing")) {
      onSuccess();
    } else {
      setEnviando(false);
    }
  }

  return (
    <form onSubmit={pagar}>
      <PaymentElement options={{ layout: "tabs" }} />
      {erro && <p className="mt-3 text-sm text-laranja">{erro}</p>}
      <button
        type="submit"
        disabled={!stripe || enviando}
        className="mt-5 flex w-full items-center justify-center gap-2 rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-medium text-on-brand hover:bg-brand-600 disabled:opacity-60 disabled:cursor-not-allowed"
      >
        {enviando ? (
          <>
            <LocufySpin size={14} /> Processando…
          </>
        ) : (
          rotuloBotao
        )}
      </button>
    </form>
  );
}

type CheckoutPagamentoProps = {
  onSuccess: () => void;
  // Endpoint de billing que cria a assinatura e devolve { client_secret, tipo } (ex.: /billing/checkout);
  // client_secret nulo = cartão salvo já está na assinatura, nada a confirmar no navegador.
  // O mesmo endpoint aceita "usar_cartao_salvo" pra reusar o ultimo cartao sem PaymentElement.
  endpoint: string;
  body?: Record<string, unknown>;
  // O que está sendo contratado, acima do cartão -- a pessoa confere o valor antes de pagar.
  resumo?: React.ReactNode;
  // Pra onde o banco devolve quando o pagamento exige sair da pagina (3DS com redirecionamento).
  // Sem valor, volta pra pagina atual.
  returnUrl?: string;
  rotuloBotao?: string;
};

type CheckoutModalProps = CheckoutPagamentoProps & {
  open: boolean;
  onClose: () => void;
  titulo?: string;
};

// Checkout transparente de verdade: formulario proprio (Tailwind, LocufySpin, texto de
// erro no mesmo padrao do resto do app) -- so' o campo de cartao em si vem do Stripe
// (<PaymentElement>, obrigatorio por PCI compliance), estilizado via `appearance` pra
// combinar com o tema. O client_secret vem de uma Subscription/PaymentIntent criada direto
// via API (ver stripe_client.py), nao de uma Checkout Session -- sem UI pronta do Stripe.
export default function CheckoutModal({ open, onClose, titulo = "Pagamento", ...pagamento }: CheckoutModalProps) {
  return (
    <Modal open={open} onClose={onClose} title={titulo} maxWidthClassName="max-w-lg">
      {open && <CheckoutPagamento {...pagamento} />}
    </Modal>
  );
}

/** O mesmo checkout do modal, dentro da pagina (passo de assinatura do cadastro e do onboarding). */
export function CheckoutPagamento({ onSuccess, endpoint, body, resumo, returnUrl, rotuloBotao = "Salvar cartão" }: CheckoutPagamentoProps) {
  // undefined == ainda checando se tem cartao salvo pra oferecer reuso.
  const [cartaoSalvo, setCartaoSalvo] = useState<Cartao | null | undefined>(undefined);
  const [modo, setModo] = useState<"salvo" | "novo">("novo");
  const [clientSecret, setClientSecret] = useState<string | null>(null);
  const [tipoSegredo, setTipoSegredo] = useState<TipoSegredo>("setup");
  const [processandoSalvo, setProcessandoSalvo] = useState(false);
  const [erro, setErro] = useState("");
  // "Tentar de novo" depois de falhar ao iniciar o pagamento (dentro da página não há modal para
  // fechar e abrir de novo).
  const [tentativa, setTentativa] = useState(0);
  const bodyKey = JSON.stringify(body ?? {});

  useEffect(() => {
    apiFetch<{ cartao: Cartao | null }>("/billing/cartao")
      .then((r) => {
        setCartaoSalvo(r.cartao);
        setModo(r.cartao ? "salvo" : "novo");
      })
      .catch(() => {
        setCartaoSalvo(null);
        setModo("novo");
      });
  }, []);

  // "novo" busca client_secret pro <PaymentElement> (fluxo de sempre). "salvo" reusa o
  // ultimo cartao anexado ao customer -- confirma direto via Stripe.js, so' completando 3DS
  // se o banco exigir (confirmCardPayment sem paymentMethod novo -- usa o ja' anexado ao PI).
  useEffect(() => {
    if (cartaoSalvo === undefined) return;
    setErro("");
    setClientSecret(null);

    if (modo === "novo") {
      apiFetch<{ client_secret: string | null; tipo?: TipoSegredo | null }>(endpoint, { method: "POST", body: JSON.stringify(body ?? {}) })
        .then((r) => {
          if (!r.client_secret) {
            // Assinatura já tem cartão (ex.: reativação): não há o que preencher.
            onSuccess();
            return;
          }
          setTipoSegredo(r.tipo === "payment" ? "payment" : "setup");
          setClientSecret(r.client_secret);
        })
        .catch((err) => setErro(err instanceof ApiError ? err.message : "Erro ao iniciar pagamento"));
      return;
    }

    let cancelado = false;
    setProcessandoSalvo(true);
    (async () => {
      try {
        const { client_secret } = await apiFetch<{ client_secret: string | null }>(endpoint, {
          method: "POST",
          body: JSON.stringify({ ...(body ?? {}), usar_cartao_salvo: true }),
        });
        // Sem mensalidade, o cartão salvo vai direto para a assinatura: nada a confirmar.
        if (!client_secret) {
          if (!cancelado) onSuccess();
          return;
        }
        const stripe = await stripePromise;
        if (!stripe || cancelado) return;

        let { paymentIntent, error } = await stripe.retrievePaymentIntent(client_secret);
        if (!error && paymentIntent?.status === "requires_action") {
          ({ paymentIntent, error } = await stripe.confirmCardPayment(client_secret));
        }
        if (cancelado) return;

        if (error || !paymentIntent) {
          setErro(error?.message || "Erro ao processar pagamento");
          setProcessandoSalvo(false);
          return;
        }
        if (paymentIntent.status === "succeeded" || paymentIntent.status === "processing") {
          onSuccess();
        } else {
          setErro("Não foi possível confirmar o pagamento com o cartão salvo.");
          setProcessandoSalvo(false);
        }
      } catch (err) {
        if (cancelado) return;
        setErro(err instanceof ApiError ? err.message : "Erro ao iniciar pagamento");
        setProcessandoSalvo(false);
      }
    })();

    return () => {
      cancelado = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [modo, cartaoSalvo, endpoint, bodyKey, tentativa]);

  const tema = typeof document !== "undefined" && document.documentElement.getAttribute("data-theme") === "light" ? "stripe" : "night";
  const options: StripeElementsOptions | undefined = clientSecret
    ? { clientSecret, appearance: { theme: tema, variables: resolverVariaveisDoTema() } }
    : undefined;

  return (
    <>
      {resumo}
      {cartaoSalvo && (
        <div className="mb-4 flex gap-2">
          <button
            type="button"
            onClick={() => setModo("salvo")}
            className={`rounded-xl border px-3 py-2 text-sm font-medium ${
              modo === "salvo"
                ? "border-acento-claro/40 bg-acento/10 text-acento-claro"
                : "border-border-strong text-fg/70 hover:bg-fg/10"
            }`}
          >
            •••• {cartaoSalvo.final} ({labelBandeira(cartaoSalvo.bandeira)})
          </button>
          <button
            type="button"
            onClick={() => setModo("novo")}
            className={`rounded-xl border px-3 py-2 text-sm font-medium ${
              modo === "novo"
                ? "border-acento-claro/40 bg-acento/10 text-acento-claro"
                : "border-border-strong text-fg/70 hover:bg-fg/10"
            }`}
          >
            Novo cartão
          </button>
        </div>
      )}

      {erro && (
        <div className="mb-3">
          <p role="alert" className="text-sm text-laranja">{erro}</p>
          {!clientSecret && !processandoSalvo && (
            <button
              type="button"
              onClick={() => setTentativa((t) => t + 1)}
              className="mt-2 rounded-xl border border-border-strong px-3 py-2 text-sm font-medium text-fg hover:bg-fg/5"
            >
              Tentar de novo
            </button>
          )}
        </div>
      )}

      {modo === "salvo" ? (
        processandoSalvo && !erro && (
          <p className="flex items-center gap-2 text-sm text-fg/65">
            <LocufySpin size={16} /> Processando com o cartão •••• {cartaoSalvo?.final}…
          </p>
        )
      ) : (
        <>
          {!clientSecret && !erro && (
            <p className="flex items-center gap-2 text-sm text-fg/65">
              <LocufySpin size={16} /> Carregando…
            </p>
          )}
          {clientSecret && options && (
            <Elements key={tema} stripe={stripePromise} options={options}>
              <Formulario onSuccess={onSuccess} returnUrl={returnUrl} rotuloBotao={rotuloBotao} tipo={tipoSegredo} />
            </Elements>
          )}
        </>
      )}
    </>
  );
}
