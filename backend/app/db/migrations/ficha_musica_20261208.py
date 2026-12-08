"""Ficha de áudio da faixa (ponto de passagem e tipo do final); aditiva."""
from sqlalchemy import inspect, text


def aplicar(engine):
    if "ficha" in {c["name"] for c in inspect(engine).get_columns("musicas")}:
        return False
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE musicas ADD COLUMN ficha JSON"))
    return True
