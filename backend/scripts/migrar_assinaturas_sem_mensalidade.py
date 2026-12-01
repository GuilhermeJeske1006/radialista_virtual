"""Troca o preço das assinaturas Stripe já existentes (R$ 69,90) pelo preço de R$ 0,00 do plano sem mensalidade.

  PYTHONPATH=. .venv/bin/python scripts/migrar_assinaturas_sem_mensalidade.py            # só lista (dry-run)
  PYTHONPATH=. .venv/bin/python scripts/migrar_assinaturas_sem_mensalidade.py --aplicar  # grava no Stripe

Pré-requisito: criar no Stripe um Price recorrente mensal de BRL 0,00 e colocar o id em STRIPE_PRICE_ID_FLEX.
Sem isso, assinaturas antigas continuariam cobrando R$ 69,90 a cada renovação. A troca é sem proração (a
mensalidade já paga do ciclo atual não é devolvida; a próxima fatura traz só o uso). Muda cobrança real em
produção: rode primeiro sem --aplicar e confira a lista. Idempotente: assinatura que já está no preço novo é pulada.
"""
import argparse
import sys


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--aplicar", action="store_true", help="atualiza as assinaturas (padrão: só lista)")
    a = ap.parse_args(argv)

    from sqlalchemy import select
    from app.billing.stripe_client import cliente, dados_stripe
    from app.config.settings import settings
    from app.db.database import SessionLocal
    from app.models.account import Account

    if not settings.stripe_price_id_flex:
        sys.exit("STRIPE_PRICE_ID_FLEX vazio: configure o Price de R$ 0,00 antes.")
    c = cliente()
    preco = c.v1.prices.retrieve(settings.stripe_price_id_flex)
    if preco.currency != "brl" or preco.unit_amount != 0 or preco.recurring.interval != "month":
        sys.exit(f"{settings.stripe_price_id_flex} não é um Price mensal de BRL 0,00.")

    with SessionLocal() as db:
        contas = db.scalars(select(Account).where(Account.stripe_subscription_id.is_not(None))).all()
        trocadas = puladas = 0
        for conta in contas:
            sub = dados_stripe(c.v1.subscriptions.retrieve(conta.stripe_subscription_id))
            if sub["status"] in ("canceled", "incomplete_expired"):
                continue
            item = sub["items"]["data"][0]
            if item["price"]["id"] == settings.stripe_price_id_flex:
                puladas += 1
                continue
            antigo = (item["price"].get("unit_amount") or 0) / 100
            print(f"conta {conta.id} · {conta.stripe_subscription_id} · {sub['status']} · R$ {antigo:.2f} -> R$ 0,00")
            if a.aplicar:
                c.v1.subscriptions.update(conta.stripe_subscription_id,
                    {"items": [{"id": item["id"], "price": settings.stripe_price_id_flex}], "proration_behavior": "none"},
                    options={"idempotency_key": f"sem-mensalidade:{conta.stripe_subscription_id}"})
            trocadas += 1
    print(f"{'trocadas' if a.aplicar else 'a trocar'}: {trocadas} · já no preço novo: {puladas}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
