import datetime

import httpx
from freezegun import freeze_time

from app.live import alertas
from app.models.canal_whatsapp import BlocoReproduzido
from app.models.notificacao import Notificacao
from app.models.programa import Programa
from app.models.radio_config import RadioConfig
from app.tts.saldo import sinalizar_saldo_voz, voz_sem_saldo

# 12h03 em São Paulo, três minutos depois do horário do programa
AGORA = "2026-12-09T15:03:00+00:00"


def _programa(db, account):
    radio = RadioConfig(account_id=account.id, timezone="America/Sao_Paulo")
    db.add(radio)
    db.flush()
    programa = Programa(radio_config_id=radio.id, nome="Flashback", horario_inicio=datetime.time(12),
                        horario_fim=datetime.time(14), estrutura_blocos=[], dias_semana=[], ativo=True)
    db.add(programa)
    db.commit()
    return programa


def _bloco(db, account, programa, dia, reproducao, token="t"):
    db.add(BlocoReproduzido(
        account_id=account.id, programa_id=programa.id, ocorrencia=f"{programa.id}:{dia}", token=token, tipo="musica",
        fala="", estado="concluido", player_id="player-1", reproducao=reproducao, musica={},
        criado_em=datetime.datetime.fromisoformat(f"{dia}T15:00:00+00:00"),
        atualizado_em=datetime.datetime.fromisoformat(f"{dia}T15:02:00+00:00")))
    db.commit()


def _titulos(db):
    return [n.titulo for n in db.query(Notificacao).all()]


@freeze_time(AGORA)
def test_avisa_uma_vez_que_o_programa_nao_comecou(db_session, account, monkeypatch):
    programa = _programa(db_session, account)
    _bloco(db_session, account, programa, "2026-12-08", {"inicio_em": "2026-12-08T15:00:00+00:00"})
    emails = []
    monkeypatch.setattr("app.notificacoes.service.enviar_email_notificacao", lambda *a: emails.append(a))

    alertas._verificar_programa(db_session, account, programa, "America/Sao_Paulo")
    alertas._verificar_programa(db_session, account, programa, "America/Sao_Paulo")

    assert _titulos(db_session) == ["Flashback não começou"]
    assert len(emails) == 1


@freeze_time(AGORA)
def test_programa_que_ninguem_transmite_nao_gera_aviso(db_session, account):
    programa = _programa(db_session, account)
    alertas._verificar_programa(db_session, account, programa, "America/Sao_Paulo")
    assert _titulos(db_session) == []


@freeze_time(AGORA)
def test_avisa_bloco_sem_musica_e_cota_esgotada(db_session, account, monkeypatch):
    programa = _programa(db_session, account)
    _bloco(db_session, account, programa, "2026-12-09", {
        "inicio_em": "2026-12-09T15:00:00+00:00",
        "tentativas": [{"resultado": "falhou", "iniciou": False}]})
    monkeypatch.setattr(alertas, "cota_youtube_esgotada", lambda: True)
    monkeypatch.setattr("app.notificacoes.service.enviar_email_notificacao", lambda *a: None)

    alertas._verificar_programa(db_session, account, programa, "America/Sao_Paulo")

    assert sorted(_titulos(db_session)) == ["Cota do YouTube esgotada", "Flashback: bloco sem música"]


def test_so_recusa_por_saldo_marca_a_voz():
    def erro(status, corpo):
        pedido = httpx.Request("POST", "https://voz.example/tts")
        return httpx.HTTPStatusError("x", request=pedido, response=httpx.Response(status, json=corpo, request=pedido))

    sinalizar_saldo_voz(erro(429, {"detail": {"status": "rate_limit"}}))
    sinalizar_saldo_voz(TimeoutError())
    assert not voz_sem_saldo()
    sinalizar_saldo_voz(erro(401, {"detail": {"status": "quota_exceeded"}}))
    assert voz_sem_saldo()
