"""Grava no catálogo as fichas de áudio calculadas fora do servidor (scripts/precalcular_cortes_catalogo.py).

    python -m app.live.importar_fichas < fichas.jsonl          # grava
    python -m app.live.importar_fichas --conferir < fichas.jsonl   # só conta o que mudaria

Aproveita o início do vocal que ainda estiver no cache Redis (vence em 30 dias). Ficha marcada como "manual" no banco
(ajuste feito por escuta) não é sobrescrita."""
import argparse
import datetime
import json
import sys
from collections import Counter

from app.config.redis_client import redis_client
from app.db.database import SessionLocal
from app.models.musica import Musica

CAMPOS = ("video_id", "inicio", "fim", "tipo_final")


def _vocal_em_cache(video_id: str, inicio: int) -> float | None:
    try:
        return float(redis_client.get(f"cache:musica_inicio_vocal:{video_id}:{inicio}") or "")
    except ValueError:
        return None


def importar(db, linhas, conferir: bool = False) -> dict:
    contagem = Counter()
    for linha in linhas:
        if not linha.strip():
            continue
        dados = json.loads(linha)
        musicas = db.query(Musica).filter(Musica.youtube_video_id == dados["video_id"]).all()
        if not musicas:
            contagem["sem_faixa"] += 1
            continue
        for musica in musicas:
            atual = musica.ficha or {}
            if atual.get("manual") and atual.get("video_id") == dados["video_id"]:
                contagem["manual_preservada"] += 1
                continue
            inicio = max(musica.youtube_inicio_segundos or 0, dados.get("inicio") or 0)
            ficha = {**{c: dados.get(c) for c in CAMPOS},
                     "inicio_vocal": _vocal_em_cache(dados["video_id"], inicio),
                     "calculado_em": datetime.date.today().isoformat()}
            contagem["gravada"] += 1
            contagem[f"final_{ficha['tipo_final'] or 'sem_tipo'}"] += 1
            if not conferir:
                musica.ficha = ficha
    if not conferir:
        db.commit()
    return dict(contagem)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--conferir", action="store_true")
    args = parser.parse_args()
    with SessionLocal() as db:
        print(json.dumps(importar(db, sys.stdin, args.conferir), ensure_ascii=False))


if __name__ == "__main__":
    main()
