"""Plano do Flashback, itens 1 e 3: reserva de faixa no preparo, liberação do que não tocou, registro das tentativas
e primeiro desfecho preservado."""
import datetime

import pytest
from fastapi import HTTPException

from app.config.redis_client import redis_client
from app.live.as_run import confirmar_evento, registrar_envio
from app.live.router import _historico_musicas, _registrar_historico_persistente, _registrar_musica_tocada
from app.live.music import MusicaEncontrada
from app.models.as_run_evento import AsRunEvento
from app.models.canal_whatsapp import BlocoReproduzido
from app.models.musica_historico import MusicaHistorico
from app.models.programa import Programa
from app.models.radio_config import RadioConfig
from app.whatsapp.atendimento import ocorrencia
from app.whatsapp.transmissao import (CancelamentoPreparo, EventoPlayer, FaixaExecutada, TentativaFaixa,
                                      cancelar_preparo, evento_player)

PLAYER = "player-teste-1"


@pytest.fixture
def programa(db_session, account):
    radio = RadioConfig(account_id=account.id, nome_locutor="Rick", timezone="America/Sao_Paulo")
    db_session.add(radio)
    db_session.flush()
    p = Programa(radio_config_id=radio.id, nome="Flashback", horario_inicio=datetime.time(12),
                 horario_fim=datetime.time(14), estrutura_blocos=[])
    db_session.add(p)
    db_session.commit()
    return p


def preparar(db, account, programa, video_id, titulo, artista, fala="", numero=1):
    """O que o /proxima faz com um bloco de música: reserva a faixa, grava o bloco e o as-run."""
    faixa = MusicaEncontrada(video_id=video_id, titulo=titulo, canal=artista)
    _registrar_musica_tocada(programa.id, faixa)
    _registrar_historico_persistente(db, programa.id, faixa, f"{artista} - {titulo}", origem="auto")
    evento = registrar_envio(db, account.id, programa.id, "musica", fala, video_id=video_id)
    radio = db.get(RadioConfig, programa.radio_config_id)
    bloco = BlocoReproduzido(
        account_id=account.id, programa_id=programa.id, ocorrencia=ocorrencia(programa, radio.timezone),
        token=f"token-{numero}", tipo="musica", fala=fala,
        musica={"titulo": titulo, "planejadas": [{"video_id": video_id, "titulo": titulo, "canal": artista}]},
        reproducao={"as_run_evento_id": evento},
    )
    db.add(bloco)
    db.commit()
    return bloco


def enviar(db, account, bloco, estado, **campos):
    return evento_player(bloco.id, EventoPlayer(token=bloco.token, player_id=PLAYER, estado=estado, **campos),
                         account, db)


def historico(db, programa):
    return [m.video_id for m in db.query(MusicaHistorico).filter_by(programa_id=programa.id)
            .order_by(MusicaHistorico.id)]


def test_faixa_preparada_e_cancelada_volta_a_concorrer(db_session, account, programa):
    bloco = preparar(db_session, account, programa, "v-heaven", "Heaven Is a Place on Earth", "Belinda Carlisle")
    assert "v-heaven" in _historico_musicas(programa.id)[0]

    resposta = cancelar_preparo(bloco.id, CancelamentoPreparo(token=bloco.token), account, db_session)
    repetida = cancelar_preparo(bloco.id, CancelamentoPreparo(token=bloco.token), account, db_session)

    assert resposta == repetida == {"estado": "cancelado"}
    ids, titulos, canais = _historico_musicas(programa.id)
    assert (ids, titulos, canais) == (set(), set(), {})
    assert historico(db_session, programa) == []
    # O que foi planejado continua registrado na edição.
    assert bloco.musica["planejadas"][0]["video_id"] == "v-heaven" and bloco.musica["liberadas"] == ["v-heaven"]
    assert db_session.get(AsRunEvento, bloco.reproducao["as_run_evento_id"]).status == "cancelado"
    with pytest.raises(HTTPException) as erro:
        enviar(db_session, account, bloco, "reproduzindo")
    assert erro.value.status_code == 409


def test_cancelar_com_token_errado_nao_muda_nada(db_session, account, programa):
    bloco = preparar(db_session, account, programa, "v1", "One", "U2")
    with pytest.raises(HTTPException):
        cancelar_preparo(bloco.id, CancelamentoPreparo(token="outro"), account, db_session)
    assert historico(db_session, programa) == ["v1"]


def test_bloco_deixado_para_tras_e_descartado_quando_o_seguinte_toca(db_session, account, programa):
    pulado = preparar(db_session, account, programa, "v1", "One", "U2", numero=1)
    seguinte = preparar(db_session, account, programa, "v2", "Africa", "Toto", numero=2)

    enviar(db_session, account, seguinte, "reproduzindo")

    db_session.refresh(pulado)
    assert pulado.estado == "cancelado" and pulado.reproducao["motivo"] == "preparo_descartado"
    assert historico(db_session, programa) == ["v2"]


def test_erro_antes_de_comecar_libera_a_planejada_e_registra_a_substituta(db_session, account, programa):
    bloco = preparar(db_session, account, programa, "v-one", "One", "U2", fala="Agora, U2 com One.")
    enviar(db_session, account, bloco, "reproduzindo")
    substituta = MusicaEncontrada(video_id="v-sub", titulo="Africa", canal="Toto")
    _registrar_historico_persistente(db_session, programa.id, substituta, "Toto - Africa", origem="auto")

    enviar(db_session, account, bloco, "concluido", falhas=["erro_150"], motivo="erro_150",
           faixas_executadas=[FaixaExecutada(video_id="v-sub", titulo="Africa")],
           tentativas=[
               TentativaFaixa(video_id="v-one", titulo="One", resultado="falhou", motivo="erro_150"),
               TentativaFaixa(video_id="v-sub", titulo="Africa", resultado="concluida", iniciou=True, substituta=True),
           ])

    db_session.refresh(bloco)
    assert [t["resultado"] for t in bloco.reproducao["tentativas"]] == ["falhou", "concluida"]
    assert bloco.reproducao["anuncio_divergente"] is True and bloco.reproducao["falhas"] == ["erro_150"]
    assert bloco.musica["executadas"][0]["video_id"] == "v-sub"
    assert historico(db_session, programa) == ["v-sub"]


def test_faixa_ouvida_em_parte_continua_no_historico(db_session, account, programa):
    bloco = preparar(db_session, account, programa, "v1", "One", "U2")
    enviar(db_session, account, bloco, "reproduzindo")
    enviar(db_session, account, bloco, "falhou", tentativas=[
        TentativaFaixa(video_id="v1", titulo="One", resultado="falhou", iniciou=True, motivo="reproducao_travou")])
    assert historico(db_session, programa) == ["v1"]


def test_painel_sem_tentativas_nao_libera_nada(db_session, account, programa):
    bloco = preparar(db_session, account, programa, "v1", "I'm Still Standing", "Elton John")
    enviar(db_session, account, bloco, "reproduzindo")
    enviar(db_session, account, bloco, "concluido")
    assert historico(db_session, programa) == ["v1"]


def test_primeiro_desfecho_vale_e_o_retorno_tardio_fica_no_diagnostico(db_session, account, programa):
    bloco = preparar(db_session, account, programa, "v1", "One", "U2")
    enviar(db_session, account, bloco, "reproduzindo")
    enviar(db_session, account, bloco, "falhou", motivo="erro_5")
    assert enviar(db_session, account, bloco, "concluido") == {"estado": "falhou"}
    assert enviar(db_session, account, bloco, "concluido") == {"estado": "falhou"}
    db_session.refresh(bloco)
    assert [t["estado"] for t in bloco.reproducao["tardios"]] == ["concluido"]

    evento_id = bloco.reproducao["as_run_evento_id"]
    confirmar_evento(db_session, account.id, programa.id, evento_id, "falhou")
    assert confirmar_evento(db_session, account.id, programa.id, evento_id, "confirmado").status == "falhou"


def test_reserva_libera_so_a_linha_do_bloco_e_preserva_execucao_anterior(db_session, account, programa):
    faixa = MusicaEncontrada(video_id="v1", titulo="One", canal="U2")
    _registrar_musica_tocada(programa.id, faixa)
    antiga = MusicaHistorico(programa_id=programa.id, video_id="v1", titulo="One", canal="U2", query="q",
                             query_normalizada="q", origem="auto",
                             criado_em=datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=3))
    db_session.add(antiga)
    db_session.commit()
    bloco = preparar(db_session, account, programa, "v1", "One", "U2")
    cancelar_preparo(bloco.id, CancelamentoPreparo(token=bloco.token), account, db_session)
    assert [m.id for m in db_session.query(MusicaHistorico)] == [antiga.id]
    assert redis_client.hgetall(f"musicas_tocadas:canais:{programa.id}") == {"u2": "1"}


def test_pausa_no_meio_da_faixa_anunciada_nao_e_anuncio_divergente(db_session, account, programa):
    bloco = preparar(db_session, account, programa, "v1", "One", "U2", fala="Agora, U2.")
    enviar(db_session, account, bloco, "reproduzindo")
    enviar(db_session, account, bloco, "interrompido", tentativas=[
        TentativaFaixa(video_id="v1", titulo="One", resultado="interrompida", iniciou=True)])
    assert "anuncio_divergente" not in bloco.reproducao and historico(db_session, programa) == ["v1"]
