"""Bordões e palavras dominantes na última hora de um programa com curadoria.

Na edição de 02/12/2026, "depois" apareceu em 23 dos 47 blocos, "almoço" em 20 e "Aumenta esse volume" em 11. O
controle por histórico recente não alcança uma hora, então as falas ficam registradas aqui com o instante em que vão
ao ar. Limite de teste: duas ocorrências por hora para cada expressão.
"""
import datetime
import json

from app.config.redis_client import redis_client
from app.live.identidade_musical import normalizar

LIMITE_POR_HORA = 2
# Palavra solta só vira instrução no prompt; expressão (duas palavras ou mais) também motiva a reescrita única.
EXPRESSOES = ("depois", "almoço", "aumenta esse volume", "pista", "malharia", "olha só", "e já que", "no volante")
_JANELA_S = 3600
_TTL_S = 6 * 60 * 60


def _chave(programa_id: int) -> str:
    return f"falas_da_hora:{programa_id}"


def registrar(programa_id: int, fala: str, instante: datetime.datetime) -> None:
    chave = _chave(programa_id)
    redis_client.rpush(chave, json.dumps([instante.timestamp(), fala], ensure_ascii=False))
    redis_client.ltrim(chave, -60, -1)
    redis_client.expire(chave, _TTL_S)


def _ocorrencias(texto: str, expressao: str) -> int:
    return f" {texto} ".count(f" {normalizar(expressao)} ")


def saturadas(programa_id: int, instante: datetime.datetime) -> tuple[str, ...]:
    """Expressões que já chegaram ao limite na hora anterior a `instante`."""
    desde = instante.timestamp() - _JANELA_S
    falas = [normalizar(texto) for quando, texto in map(json.loads, redis_client.lrange(_chave(programa_id), 0, -1))
             if quando > desde]
    return tuple(e for e in EXPRESSOES if sum(_ocorrencias(f, e) for f in falas) >= LIMITE_POR_HORA)


def na_fala(fala: str, expressoes: tuple[str, ...]) -> list[str]:
    texto = normalizar(fala)
    return [e for e in expressoes if _ocorrencias(texto, e)]
