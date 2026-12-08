"""Marca, por alguns minutos, que o provedor de voz recusou por falta de saldo -- quem avisa o dono é
app.live.alertas. Falha aberta: sem Redis, não há marca."""
import httpx

from app.config.redis_client import redis_sessao

_CHAVE = "cb:voz_sem_saldo"
_TTL_S = 15 * 60


def _recusa_por_saldo(erro: BaseException) -> bool:
    if not isinstance(erro, httpx.HTTPStatusError):
        return False
    if erro.response.status_code == 402:
        return True
    try:
        detalhe = erro.response.json().get("detail")
        return isinstance(detalhe, dict) and detalhe.get("status") in ("quota_exceeded", "payment_issue")
    except Exception:  # noqa: BLE001 - corpo ainda não lido (streaming) ou fora do formato
        return False


def sinalizar_saldo_voz(erro: BaseException) -> None:
    if _recusa_por_saldo(erro):
        redis_sessao.set(_CHAVE, "1", ex=_TTL_S)


def voz_sem_saldo() -> bool:
    return bool(redis_sessao.get(_CHAVE))
