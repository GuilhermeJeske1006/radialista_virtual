import json

import httpx
import pytest

from app.config.redis_client import redis_client
from app.live.music import MusicaEncontrada
from app.live.song_service import (
    buscar_ou_criar_musica,
    dividir_artista_titulo,
    resolver_musica_catalogada,
)
from app.models.musica import Musica


def test_dividir_artista_titulo_separa_artista_e_titulo():
    assert dividir_artista_titulo("Jorge & Mateus - Propaganda") == ("Jorge & Mateus", "Propaganda")


def test_dividir_artista_titulo_sem_formato_esperado_devolve_none():
    assert dividir_artista_titulo("so um nome qualquer") is None
    assert dividir_artista_titulo(" - ") is None


def test_buscar_ou_criar_musica_deduplica_por_normalizacao(db_session):
    primeira = buscar_ou_criar_musica(db_session, "Propaganda", "Jorge & Mateus")
    segunda = buscar_ou_criar_musica(db_session, "propaganda", "jorge e mateus")

    assert primeira.id == segunda.id
    assert db_session.query(Musica).count() == 1


def test_buscar_ou_criar_musica_titulos_diferentes_nao_deduplicam(db_session):
    primeira = buscar_ou_criar_musica(db_session, "Propaganda", "Jorge & Mateus")
    segunda = buscar_ou_criar_musica(db_session, "Cheia de Manias", "Jorge & Mateus")

    assert primeira.id != segunda.id
    assert db_session.query(Musica).count() == 2


def test_resolver_musica_catalogada_busca_youtube_e_persiste(db_session, monkeypatch):
    monkeypatch.setattr("app.live.song_service.obter_fim_seguro", lambda video_id, duracao: None)

    chamadas = []

    def _fake_buscar_musica(query, **kwargs):
        chamadas.append(query)
        return MusicaEncontrada(
            video_id="abc123",
            titulo="Propaganda",
            canal="Jorge e Mateus Oficial",
            duracao_segundos=200,
            descricao="uma musica",
            tags=["sertanejo"],
            ano="2015",
        )

    monkeypatch.setattr("app.live.song_service.buscar_musica", _fake_buscar_musica)

    resultado = resolver_musica_catalogada(db_session, "Propaganda", "Jorge & Mateus")

    assert resultado is not None
    assert resultado.video_id == "abc123"
    assert chamadas == ["Jorge & Mateus - Propaganda"]

    musica = db_session.query(Musica).one()
    assert musica.youtube_video_id == "abc123"
    assert musica.youtube_metadados == {"descricao": "uma musica", "tags": ["sertanejo"], "ano": "2015"}


def test_resolver_musica_catalogada_reaproveita_sem_buscar_de_novo(db_session, monkeypatch):
    monkeypatch.setattr("app.live.song_service.obter_fim_seguro", lambda video_id, duracao: None)

    chamadas = []
    monkeypatch.setattr(
        "app.live.song_service.buscar_musica",
        lambda query, **kwargs: chamadas.append(query) or MusicaEncontrada(video_id="abc123", titulo="Propaganda", canal="Jorge e Mateus Oficial"),
    )

    resolver_musica_catalogada(db_session, "Propaganda", "Jorge & Mateus")
    resultado = resolver_musica_catalogada(db_session, "Propaganda", "Jorge & Mateus")

    assert resultado is not None
    assert resultado.video_id == "abc123"
    assert len(chamadas) == 1


def test_resolver_musica_catalogada_ja_tocado_devolve_none_sem_buscar(db_session, monkeypatch):
    monkeypatch.setattr("app.live.song_service.obter_fim_seguro", lambda video_id, duracao: None)
    monkeypatch.setattr(
        "app.live.song_service.buscar_musica",
        lambda query, **kwargs: MusicaEncontrada(video_id="abc123", titulo="Propaganda", canal="Jorge e Mateus Oficial"),
    )
    resolver_musica_catalogada(db_session, "Propaganda", "Jorge & Mateus")

    chamadas_apos_resolvida = []
    monkeypatch.setattr(
        "app.live.song_service.buscar_musica",
        lambda query, **kwargs: chamadas_apos_resolvida.append(query),
    )

    resultado = resolver_musica_catalogada(
        db_session, "Propaganda", "Jorge & Mateus", evitar_video_ids={"abc123"}
    )

    assert resultado is None
    assert chamadas_apos_resolvida == []


def test_resolver_musica_catalogada_lock_ocupado_nao_duplica_busca(db_session, monkeypatch):
    """Simula outro processo ja' resolvendo a mesma Musica: lock ocupado -- esta chamada
    desiste em vez de disparar uma 2a busca YouTube em paralelo pra' mesma faixa."""
    musica_db = buscar_ou_criar_musica(db_session, "Propaganda", "Jorge & Mateus")
    redis_client.set(f"lock:musica_youtube:{musica_db.id}", "1", nx=True, ex=30)

    chamadas = []
    monkeypatch.setattr(
        "app.live.song_service.buscar_musica",
        lambda query, **kwargs: chamadas.append(query),
    )

    resultado = resolver_musica_catalogada(db_session, "Propaganda", "Jorge & Mateus")

    assert resultado is None
    assert chamadas == []


def test_resolver_musica_catalogada_sem_resultado_youtube_nao_persiste(db_session, monkeypatch):
    monkeypatch.setattr("app.live.song_service.buscar_musica", lambda query, **kwargs: None)

    resultado = resolver_musica_catalogada(db_session, "Musica Inexistente", "Artista Desconhecido")

    assert resultado is None
    musica = db_session.query(Musica).one()
    assert musica.youtube_video_id is None
    assert musica.status == "sem_correspondencia"


@pytest.mark.parametrize("cache_disponivel", [True, False])
@pytest.mark.parametrize("com_video_salvo", [True, False])
def test_resolucao_interrompida_por_cota_preserva_catalogo(
    db_session, monkeypatch, cache_disponivel, com_video_salvo,
):
    from app.live import music

    musica = buscar_ou_criar_musica(db_session, "Take on Me", "a-ha")
    if com_video_salvo:
        musica.youtube_video_id = "clipe-salvo"
        musica.youtube_titulo = "a-ha - Take on Me (Official Video)"
        musica.youtube_canal = "a-ha"
        musica.youtube_metadados = {"descricao": "Clipe original"}
        musica.status = "resolvida"
        db_session.commit()

    monkeypatch.setattr(music.settings, "youtube_api_key", "fake-key")
    monkeypatch.setattr(music.httpx, "get", lambda *a, **k: httpx.Response(429))
    if not cache_disponivel:
        monkeypatch.setattr(music.redis_client, "set", lambda *a, **k: None)

    assert resolver_musica_catalogada(db_session, "Take on Me", "a-ha", somente_estudio=True) is None
    db_session.refresh(musica)
    if com_video_salvo:
        assert musica.youtube_video_id == "clipe-salvo"
        assert musica.youtube_metadados == {"descricao": "Clipe original"}
        assert musica.status == "resolvida"
    else:
        assert musica.youtube_video_id is None
        assert musica.status == "pendente"
    assert not redis_client.exists(f"lock:musica_youtube:{musica.id}")


@pytest.mark.parametrize("obra_encontrada", [True, False])
def test_cota_na_duracao_preserva_o_catalogo_se_as_buscas_em_cache_nao_resolvem(
    db_session, monkeypatch, obra_encontrada,
):
    from app.live import music

    faixa = buscar_ou_criar_musica(db_session, "Take on Me", "a-ha")
    faixa.youtube_video_id = "clipe-salvo"
    faixa.youtube_titulo = "a-ha - Take on Me (Official Video)"
    faixa.youtube_canal = "a-ha"
    faixa.status = "resolvida"
    db_session.commit()

    titulo = "Take on Me" if obra_encontrada else "Another Song"
    itens = [{"id": {"videoId": "audio-novo"}, "snippet": {"title": titulo, "channelTitle": "a-ha - Topic"}}]
    for consulta in ("a-ha - take on me", "a-ha - take on me official audio"):
        redis_client.set(f"cache:youtube_busca:{consulta}", json.dumps(itens))
    monkeypatch.setattr(music.settings, "youtube_api_key", "fake-key")
    monkeypatch.setattr(music.redis_client, "set", lambda *a, **k: None)

    def youtube_sem_cota(url, **kwargs):
        assert url == music.YOUTUBE_VIDEOS_URL  # search.list usa as duas respostas em cache
        return httpx.Response(429)

    monkeypatch.setattr(music.httpx, "get", youtube_sem_cota)

    resultado = resolver_musica_catalogada(db_session, "Take on Me", "a-ha", somente_estudio=True)

    db_session.refresh(faixa)
    assert faixa.status == "resolvida"
    assert not music.cota_youtube_esgotada()
    if obra_encontrada:
        assert (resultado.video_id, resultado.duracao_segundos) == ("audio-novo", None)
        assert faixa.youtube_video_id == "audio-novo"
    else:
        assert resultado is None
        assert faixa.youtube_video_id == "clipe-salvo"


def test_resolver_musica_catalogada_resolve_de_novo_video_instrumental_salvo(db_session, monkeypatch):
    """Catalogo resolvido antes do filtro de cantada virar obrigatorio pode ter guardado versao
    instrumental -- nao devolve ela, busca de novo (ja com exigir_cantada)."""
    from app.live.song_service import resolver_musica_catalogada
    from app.models.musica import Musica

    db_session.add(Musica(
        titulo="Evidencias", artista="Chitaozinho", titulo_normalizado="evidencias",
        artista_normalizado="chitaozinho", youtube_video_id="instr1",
        youtube_titulo="Evidencias (Instrumental)", youtube_canal="Canal", status="resolvida",
    ))
    db_session.commit()
    chamadas = []

    def fake_buscar(query, **kwargs):
        chamadas.append(kwargs.get("exigir_cantada"))
        return MusicaEncontrada(video_id="cantada1", titulo="Evidencias", canal="Chitaozinho - Topic")

    monkeypatch.setattr("app.live.song_service.buscar_musica", fake_buscar)
    monkeypatch.setattr("app.live.song_service.obter_fim_seguro", lambda video_id, duracao: None)

    resultado = resolver_musica_catalogada(db_session, "Evidencias", "Chitaozinho")
    assert resultado.video_id == "cantada1"
    assert chamadas == [True]


def test_musica_catalogada_traz_inicio_do_vocal_medido_a_partir_do_inicio_salvo(db_session, monkeypatch):
    monkeypatch.setattr("app.live.song_service.obter_fim_seguro", lambda video_id, duracao: None)
    chamadas = []
    monkeypatch.setattr(
        "app.live.song_service.obter_inicio_vocal",
        lambda video_id, inicio, duracao, **kwargs: chamadas.append((video_id, inicio, duracao)) or 21.0,
    )
    monkeypatch.setattr(
        "app.live.song_service.buscar_musica",
        lambda query, **kwargs: MusicaEncontrada(
            video_id="abc123", titulo="Propaganda", canal="Jorge & Mateus", inicio_segundos=4, duracao_segundos=200,
        ),
    )

    resolver_musica_catalogada(db_session, "Propaganda", "Jorge & Mateus")  # 1a vez: busca no YouTube
    reaproveitada = resolver_musica_catalogada(db_session, "Propaganda", "Jorge & Mateus")  # 2a: vem do catalogo

    assert reaproveitada.inicio_vocal_segundos == 21.0
    assert chamadas == [("abc123", 4, 200)]


def test_videoclipe_e_versao_12_polegadas_do_catalogo_sao_resolvidos_de_novo(db_session, monkeypatch):
    """30/11/2026: Hot Stuff foi ao ar na versão '12" Version' (6m48s) e Girls Just Want to Have Fun no videoclipe."""
    monkeypatch.setattr("app.live.song_service.obter_fim_seguro", lambda video_id, duracao: None)
    for artista, titulo, canal, antigo, novo in [
        ("Donna Summer", "Hot Stuff", "Donna Summer - Topic", 'Hot Stuff (12" Version)', "Hot Stuff"),
        ("Cyndi Lauper", "Girls Just Want to Have Fun", "CyndiLauperVEVO",
         "Cyndi Lauper - Girls Just Want To Have Fun (Official Video)", "Girls Just Want to Have Fun"),
    ]:
        musica = buscar_ou_criar_musica(db_session, titulo, artista)
        musica.youtube_video_id, musica.youtube_titulo, musica.youtube_canal = f"velho-{titulo[:3]}", antigo, canal
        db_session.commit()
        buscas = []

        def _buscar(query, _titulo=novo, _canal=canal, **kwargs):
            buscas.append(query)
            return MusicaEncontrada(video_id=f"novo-{_titulo[:3]}", titulo=_titulo, canal=_canal, duracao_segundos=230)

        monkeypatch.setattr("app.live.song_service.buscar_musica", _buscar)
        resultado = resolver_musica_catalogada(db_session, titulo, artista, somente_estudio=True)
        assert buscas and resultado.video_id == f"novo-{titulo[:3]}"


def test_catalogo_de_estudio_limpo_nao_e_buscado_de_novo(db_session, monkeypatch):
    musica = buscar_ou_criar_musica(db_session, "Take on Me", "a-ha")
    musica.youtube_video_id, musica.youtube_titulo, musica.youtube_canal = "ok1", "Take on Me", "a-ha - Topic"
    db_session.commit()
    monkeypatch.setattr("app.live.song_service.buscar_musica",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("não deveria buscar")))
    assert resolver_musica_catalogada(db_session, "Take on Me", "a-ha", somente_estudio=True).video_id == "ok1"
