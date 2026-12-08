"""Avisa o dono da rádio, por notificação e e-mail, do que está calando o programa sem ninguém ver: YouTube sem cota,
IA ou voz sem saldo, bloco que não conseguiu tocar nada e programa que não começou. Roda no scheduler, uma vez por
minuto; cada problema avisa uma vez por dia e por conta. Só observa: nunca muda o que está no ar."""
import datetime
import logging
from zoneinfo import ZoneInfo

from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from app.config.redis_client import redis_client
from app.db.database import SessionLocal
from app.guardrails.schedule import programa_no_ar, segundos_ate_inicio_hoje
from app.live.music import cota_youtube_esgotada
from app.llm.economia import llm_indisponivel
from app.models.account import Account
from app.models.canal_whatsapp import BlocoReproduzido
from app.models.programa import Programa
from app.models.radio_config import RadioConfig
from app.notificacoes.service import notificar_admins
from app.tts.saldo import voz_sem_saldo

logger = logging.getLogger("radialista.live.alertas")

# depois do horário marcado: antes disso o início pode só estar atrasado; muito depois, o aviso já não ajuda
_ATRASO_MIN_S, _ATRASO_MAX_S = 120, 20 * 60
# só espera transmissão de programa que alguém vem transmitindo
_DIAS_DE_USO = 7
_JANELA_BLOCOS = datetime.timedelta(minutes=3)


def _avisar(db: Session, account: Account, chave: str, titulo: str, mensagem: str) -> bool:
    hoje = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    try:
        # sem Redis não há como saber se já avisou: melhor calar do que mandar um e-mail por minuto
        if not redis_client.set(f"alerta_aovivo:{account.id}:{chave}:{hoje}", "1", nx=True, ex=24 * 3600):
            return False
    except RedisError:
        logger.warning("Alerta não enviado: Redis indisponível (%s)", chave)
        return False
    notificar_admins(db, account, "ao_vivo", titulo, mensagem, link="/ao-vivo", enviar_email=True)
    logger.warning("alerta_aovivo account_id=%s chave=%s", account.id, chave)
    return True


def _usado_recentemente(db: Session, programa: Programa) -> bool:
    desde = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=_DIAS_DE_USO)
    return db.query(BlocoReproduzido.id).filter(
        BlocoReproduzido.programa_id == programa.id, BlocoReproduzido.player_id.is_not(None),
        BlocoReproduzido.criado_em >= desde).first() is not None


def _comecou_hoje(db: Session, programa: Programa, timezone: str) -> bool:
    hoje = datetime.datetime.now(ZoneInfo(timezone)).date().isoformat()
    blocos = db.query(BlocoReproduzido.reproducao).filter_by(programa_id=programa.id,
                                                             ocorrencia=f"{programa.id}:{hoje}").all()
    return any((reproducao or {}).get("inicio_em") for (reproducao,) in blocos)


def _sem_nenhuma_faixa(db: Session, programa: Programa) -> bool:
    desde = datetime.datetime.now(datetime.timezone.utc) - _JANELA_BLOCOS
    blocos = db.query(BlocoReproduzido.reproducao).filter(
        BlocoReproduzido.programa_id == programa.id, BlocoReproduzido.atualizado_em >= desde).all()
    for (reproducao,) in blocos:
        tentativas = (reproducao or {}).get("tentativas")
        if tentativas and not any(t.get("iniciou") or t.get("resultado") == "concluida" for t in tentativas):
            return True
    return False


def _verificar_programa(db: Session, account: Account, programa: Programa, timezone: str) -> None:
    if not programa_no_ar(programa, timezone) or not _usado_recentemente(db, programa):
        return
    segundos = segundos_ate_inicio_hoje(programa, timezone)
    if segundos is not None and _ATRASO_MIN_S <= -segundos <= _ATRASO_MAX_S and not _comecou_hoje(db, programa, timezone):
        _avisar(db, account, f"nao_comecou:{programa.id}", f"{programa.nome} não começou",
                "Passaram do horário marcado e nenhum player pôs o programa no ar. Abra o painel Ao vivo e inicie "
                "a transmissão.")
    if cota_youtube_esgotada():
        _avisar(db, account, "cota_youtube", "Cota do YouTube esgotada",
                "A busca de músicas novas parou até a cota zerar. O programa segue com o catálogo já conferido.")
    if llm_indisponivel():
        _avisar(db, account, "ia_sem_saldo", "IA do locutor indisponível",
                "O provedor recusou a geração por falta de saldo ou credencial. O ar está sem falas novas.")
    if voz_sem_saldo():
        _avisar(db, account, "voz_sem_saldo", "Voz sem saldo",
                "O provedor de voz recusou a síntese por falta de saldo. As falas estão saindo sem áudio.")
    if _sem_nenhuma_faixa(db, programa):
        _avisar(db, account, f"sem_musica:{programa.id}", f"{programa.nome}: bloco sem música",
                "Nenhuma faixa de um bloco conseguiu tocar. Confira o painel Ao vivo.")


def verificar_alertas() -> None:
    with SessionLocal() as db:
        for programa in db.query(Programa).filter_by(ativo=True).all():
            radio = db.get(RadioConfig, programa.radio_config_id)
            account = db.get(Account, radio.account_id) if radio else None
            if account is None:
                continue
            try:
                _verificar_programa(db, account, programa, radio.timezone)
            except Exception:
                db.rollback()
                logger.warning("Falha ao verificar alertas do programa_id=%s", programa.id, exc_info=True)
