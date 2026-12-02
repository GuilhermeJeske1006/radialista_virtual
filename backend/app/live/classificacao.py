"""Categoria das obras do repertório (década e origem) e a mistura planejada da edição.

Dados em app/live/dados/classificacao_repertorio.csv (ver scripts/classificar_repertorio.py). Obra sem classificação
não é favorecida nem penalizada. Os percentuais são o ponto de partida do plano do Flashback e valem para a soma de
várias edições: uma edição sozinha tem poucas faixas para distinguir valores próximos.
"""
import csv
import functools
import pathlib
from collections import Counter

from app.live.identidade_musical import normalizar

ARQUIVO = pathlib.Path(__file__).resolve().parent / "dados" / "classificacao_repertorio.csv"
META_DECADA = {"1980": 0.56, "1990": 0.24, "1970": 0.16, "outras": 0.04}
META_NACIONAL = 0.375  # meio da faixa de 35% a 40%


def chave(artista: str, titulo: str) -> tuple[str, str]:
    return normalizar(artista).replace(" ", ""), normalizar(titulo)


def decada(ano: str) -> str | None:
    if not ano.isdigit():
        return None
    base = str(int(ano) // 10 * 10)
    return base if base in META_DECADA else "outras"


@functools.lru_cache(maxsize=1)
def tabela() -> dict[tuple[str, str], dict]:
    if not ARQUIVO.exists():
        return {}
    with ARQUIVO.open(encoding="utf-8") as arquivo:
        return {chave(r["artista"], r["titulo"]): {**r, "decada": decada(r["ano"])} for r in csv.DictReader(arquivo)}


def de(artista: str, titulo: str) -> dict | None:
    return tabela().get(chave(artista, titulo))


def distribuicao(obras: list[tuple[str, str]]) -> dict:
    """Contagem por década e origem das obras (artista, título) tocadas; `sem_classificacao` fica à parte."""
    fichas = [de(a, t) for a, t in obras]
    return {
        "total": len(obras),
        "decada": dict(Counter(f["decada"] for f in fichas if f and f["decada"])),
        "origem": dict(Counter(f["origem"] for f in fichas if f)),
        "sem_classificacao": sum(1 for f in fichas if not f or not f["decada"]),
    }


def desvios(obras: list[tuple[str, str]], tolerancia: float = 0.10) -> list[str]:
    """Categorias que ficaram a mais de `tolerancia` da meta (sobre as obras classificadas)."""
    d = distribuicao(obras)
    avisos = []
    com_decada = sum(d["decada"].values())
    for nome, meta in META_DECADA.items():
        real = d["decada"].get(nome, 0) / com_decada if com_decada else 0.0
        if com_decada and abs(real - meta) > tolerancia:
            avisos.append(f"década {nome}: {real:.0%} (meta {meta:.0%})")
    com_origem = sum(d["origem"].values())
    if com_origem:
        real = d["origem"].get("nacional", 0) / com_origem
        if abs(real - META_NACIONAL) > tolerancia:
            avisos.append(f"nacional: {real:.0%} (meta {META_NACIONAL:.0%})")
    return avisos


def ordenar_por_mistura(pool: list[tuple[str, str]], tocadas: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Reordena (de forma estável) para vir primeiro a década e a origem em falta na edição. Quem chama passa só a
    janela das mais descansadas, para a mistura não atropelar a rotação."""
    d = distribuicao(tocadas)
    proxima = sum(d["decada"].values()) + 1
    querida = max(META_DECADA, key=lambda nome: META_DECADA[nome] * proxima - d["decada"].get(nome, 0))
    quer_nacional = d["origem"].get("nacional", 0) < META_NACIONAL * (sum(d["origem"].values()) + 1)

    def falta(obra):
        ficha = de(*obra)
        if not ficha:
            return (False, False)
        return (ficha["decada"] is not None and ficha["decada"] != querida,
                (ficha["origem"] == "nacional") != quer_nacional)

    return sorted(pool, key=falta)
