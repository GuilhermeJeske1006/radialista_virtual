"""Ficha de áudio no catálogo: vale mais que o cache, não vence e só descreve o próprio vídeo."""
import json

from app.live import importar_fichas, song_service
from app.models.musica import Musica


def _musica(db, **extras):
    musica = Musica(titulo="Take on Me", artista="a-ha", titulo_normalizado="take on me",
                    artista_normalizado="a ha", youtube_video_id="vid1", duracao_segundos=229, **extras)
    db.add(musica)
    db.commit()
    return musica


def _linha(**extras):
    return json.dumps({"video_id": "vid1", "duracao": 229, "inicio": 0, "fim": 213, "tipo_final": "fade", **extras})


def test_importa_e_o_catalogo_entrega_o_ponto_de_passagem(db_session):
    musica = _musica(db_session)
    assert importar_fichas.importar(db_session, [_linha()]) == {"gravada": 1, "final_fade": 1}
    encontrada = song_service._musica_encontrada_do_catalogo(musica, somente_cache=True)
    assert (encontrada.fim_segundos, encontrada.tipo_final) == (213, "fade")


def test_conferir_nao_grava(db_session):
    musica = _musica(db_session)
    importar_fichas.importar(db_session, [_linha()], conferir=True)
    assert musica.ficha is None


def test_ficha_manual_e_preservada(db_session):
    musica = _musica(db_session, ficha={"video_id": "vid1", "fim": 200, "manual": True})
    assert importar_fichas.importar(db_session, [_linha()]) == {"manual_preservada": 1}
    assert musica.ficha["fim"] == 200


def test_tocar_inteira_ignora_o_corte(db_session):
    musica = _musica(db_session, ficha={"video_id": "vid1", "fim": 213, "tipo_final": "fade", "tocar_inteira": True})
    encontrada = song_service._musica_encontrada_do_catalogo(musica, somente_cache=True)
    assert (encontrada.fim_segundos, encontrada.tipo_final) == (None, None)


def test_ficha_de_outro_video_nao_vale(db_session):
    musica = _musica(db_session, ficha={"video_id": "antigo", "fim": 90, "tipo_final": "fade"})
    assert song_service._musica_encontrada_do_catalogo(musica, somente_cache=True).fim_segundos is None
