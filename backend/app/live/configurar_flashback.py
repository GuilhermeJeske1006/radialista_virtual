"""Atalho legado: o formato flashback virou o musical com curadoria (app.live.configurar_musical).

python -m app.live.configurar_flashback --account-id 1 --programa-id 3 [--aplicar]
Mantém o perfil `flashback` e a reserva de clássicos 1970–1999.
"""
import argparse
import json

from app.db.database import SessionLocal
from app.live.configurar_musical import configurar as _configurar, ler_relogio
from app.live.musical_curado import PERFIL_LEGADO_FLASHBACK


def configurar(db, account_id: int, programa_id: int, aplicar: bool = False, relogio: dict | None = None):
    return _configurar(db, account_id, programa_id, aplicar, perfil=PERFIL_LEGADO_FLASHBACK,
                       exigir_flashback_no_nome=True, relogio=relogio)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--account-id", type=int, required=True)
    parser.add_argument("--programa-id", type=int, required=True)
    parser.add_argument("--aplicar", action="store_true")
    parser.add_argument("--relogio", help="arquivo de relógio da hora, ex.: app/live/relogios_piloto/flashback.json")
    args = parser.parse_args()
    relogio = ler_relogio(args.relogio) if args.relogio else None
    with SessionLocal() as sessao:
        print(json.dumps(configurar(sessao, args.account_id, args.programa_id, args.aplicar, relogio),
                         ensure_ascii=False))
