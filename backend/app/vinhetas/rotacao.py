"""Seleção em rotação (round-robin) do pool de vinhetas de um programa.

Combina as vinhetas vinculadas manualmente em ``programa_vinhetas`` com as vinhetas
automáticas (``origem="auto"``) ou vinculadas por ``programa_id`` do mesmo papel,
mantendo a ordem determinística e avançando o cursor no Redis (TTL 6h, falha aberta).
"""
import datetime
import logging
from typing import Callable

from sqlalchemy.orm import Session

from app.config.redis_client import redis_client
from app.models.biblioteca_audio import BibliotecaAudioItem
from app.models.programa_vinheta import ProgramaVinheta

logger = logging.getLogger("radialista.vinhetas.rotacao")

_TTL_ROTACAO_S = 6 * 60 * 60


def _tem_conteudo(item: BibliotecaAudioItem) -> bool:
    return bool(item.audio_path or (item.texto or "").strip())


def listar_vinhetas_pool(
    db: Session,
    account_id: int,
    programa_id: int,
    papel: str,
    *, preferir_vinculadas: bool = False,
) -> list[BibliotecaAudioItem]:
    """Devolve todas as vinhetas ativas com conteúdo elegíveis para ``(programa_id, papel)``.

    Inclui vínculos explícitos em ``programa_vinhetas`` e vinhetas com ``programa_id`` e
    ``papel`` iguais (como as geradas automaticamente), sem duplicar por ID.
    """
    itens: list[BibliotecaAudioItem] = []
    vistos: set[int] = set()

    vinculos = (
        db.query(ProgramaVinheta, BibliotecaAudioItem)
        .join(BibliotecaAudioItem, ProgramaVinheta.biblioteca_audio_id == BibliotecaAudioItem.id)
        .filter(
            ProgramaVinheta.programa_id == programa_id,
            ProgramaVinheta.papel == papel,
            BibliotecaAudioItem.account_id == account_id,
            BibliotecaAudioItem.ativo.is_(True),
        )
        .order_by(ProgramaVinheta.ordem.asc(), ProgramaVinheta.id.asc())
        .all()
    )
    for _, item in vinculos:
        if item.id not in vistos and _tem_conteudo(item):
            vistos.add(item.id)
            itens.append(item)

    # Abertura escolhida pela rádio não deve disputar o dia com uma abertura automática.
    if preferir_vinculadas and itens:
        return itens

    diretas = (
        db.query(BibliotecaAudioItem)
        .filter(
            BibliotecaAudioItem.account_id == account_id,
            BibliotecaAudioItem.programa_id == programa_id,
            BibliotecaAudioItem.papel == papel,
            BibliotecaAudioItem.ativo.is_(True),
        )
        .order_by(BibliotecaAudioItem.id.asc())
        .all()
    )
    for item in diretas:
        if item.id not in vistos and _tem_conteudo(item):
            vistos.add(item.id)
            itens.append(item)

    return itens


def _ler_cursor(chave: str, fallback: int) -> int:
    try:
        bruto = redis_client.get(chave)
        return int(bruto) if bruto is not None else fallback
    except Exception:
        logger.debug("rotacao_redis_indisponivel_leitura chave=%s", chave, exc_info=True)
        return fallback


def _gravar_cursor(chave: str, valor: int) -> None:
    try:
        redis_client.set(chave, str(valor), ex=_TTL_ROTACAO_S)
    except Exception:
        logger.debug("rotacao_redis_indisponivel_escrita chave=%s", chave, exc_info=True)


def selecionar_vinheta_rotacao(
    db: Session,
    account_id: int,
    programa_id: int,
    papel: str,
    *,
    filtro: Callable[[BibliotecaAudioItem], bool] | None = None,
    passo_fallback: int = 0,
    avancar: bool = True,
) -> BibliotecaAudioItem | None:
    """Seleciona a próxima vinheta elegível do pool sem repetir consecutivamente."""
    candidatas = listar_vinhetas_pool(db, account_id, programa_id, papel)
    if filtro is not None:
        candidatas = [item for item in candidatas if filtro(item)]
    if not candidatas:
        return None

    chave = f"vinheta_rotacao:{programa_id}:{papel}"
    indice = _ler_cursor(chave, passo_fallback)
    escolhida = candidatas[indice % len(candidatas)]
    if avancar:
        _gravar_cursor(chave, (indice + 1) % max(len(candidatas), 1))
    return escolhida


def selecionar_vinheta_encerramento(
    db: Session,
    account_id: int,
    programa_id: int,
    data: datetime.date | None = None,
) -> BibliotecaAudioItem | None:
    """Seleciona 1 vinheta de encerramento do pool (rotaciona pela data quando há várias)."""
    candidatas = listar_vinhetas_pool(db, account_id, programa_id, "encerramento")
    if not candidatas:
        return None
    if len(candidatas) == 1:
        return candidatas[0]
    dia = data or datetime.datetime.now(datetime.timezone.utc).date()
    return candidatas[dia.toordinal() % len(candidatas)]
