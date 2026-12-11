"""Formato musical com curadoria (ex-flashback): regressões observadas em produção em 26/11/2026 e generalização."""
import datetime
from types import SimpleNamespace as NS

import pytest

from app.live import musical_curado as flashback
from app.live.identidade_musical import corresponde, versao_de_estudio
from app.live.music import MusicaEncontrada
from app.live.router import _selecionar_musica_para_bloco, _tipo_proximo_bloco
from app.live.orcamento import orcamento_para
from app.models.programa import Programa
from app.models.radio_config import RadioConfig
from app.models.musica_historico import MusicaHistorico
from app.llm.json_utils import extrair_json
from freezegun import freeze_time


@pytest.fixture
def programa_flashback(db_session, account):
    radio = RadioConfig(account_id=account.id, nome_locutor="Rick")
    db_session.add(radio)
    db_session.flush()
    p = Programa(radio_config_id=radio.id, nome="Flashback", perfil_programacao="flashback",
                 horario_inicio=datetime.time(12), horario_fim=datetime.time(14),
                 estrutura_blocos=list(flashback.ROTEIRO), generos_musicais=["flashback"])
    db_session.add(p)
    db_session.commit()
    return p


@pytest.mark.parametrize("artista,titulo,encontrado,canal", [
    ("Tony! Toni! Toné!", "Feels Good", "Body and Soul", "Tony Bennett - Topic"),
    ("Cyndi Lauper", "Girls Just Want to Have Fun", "Time After Time", "CyndiLauperVEVO"),
    ("Furacão 2000", "Dreamin", "I'm Still Waiting", "Furacão 2000 - Topic"),
    ("Milli Vanilli", "Blame It on the Rain", "Girl You Know It's True / Blame It on the Rain", "MilliVanilliVEVO"),
])
def test_nao_substitui_obra_ou_artista(artista, titulo, encontrado, canal):
    assert not corresponde(artista, titulo, encontrado, canal)


@pytest.mark.parametrize("titulo", ["Billie Jean (1981 Home Demo)", "Blame It On The Rain (Wogan, 1989)",
                                    "Girls Just Want to Have Fun (Live)", "LUNA BALA (Super Slowed)"])
def test_reserva_rejeita_versoes_alternativas(titulo):
    assert not versao_de_estudio(titulo)


def test_remaster_nao_muda_identidade_nem_epoca_da_obra():
    assert corresponde("Cher", "If I Could Turn Back Time", "If I Could Turn Back Time (2024 Remaster)", "Cher - Topic")
    assert versao_de_estudio("If I Could Turn Back Time (2024 Remaster)")
    assert corresponde("Jorge & Mateus", "Propaganda", "Propaganda", "Jorge e Mateus Oficial")
    assert not corresponde("Prince", "1999", "1979", "Prince - Topic")
    assert corresponde("Prince", "1999", "1999", "Prince - Topic")
    assert versao_de_estudio("Madonna - Live to Tell (Official Video)", "Live to Tell")
    assert not versao_de_estudio("Madonna - Live to Tell (Live)", "Live to Tell")


def test_classificacao_aceita_objeto_cercado_e_rejeita_respostas_conflitantes():
    assert extrair_json('```json\n{"fora": [1]}\n```\n') == {"fora": [1]}
    assert extrair_json('{"fora": [1]}\nExplicação breve.') == {"fora": [1]}
    with pytest.raises(ValueError):
        extrair_json('{"fora": []}\n{"fora": [1]}')
    with pytest.raises(ValueError):
        extrair_json('{"fora": [')


def test_extrair_json_aceita_lista_do_derivador():
    assert extrair_json('[{"titulo": "a"}, {"titulo": "b"}]') == [{"titulo": "a"}, {"titulo": "b"}]
    assert extrair_json('```json\n[{"titulo": "a"}]\n```') == [{"titulo": "a"}]
    with pytest.raises(ValueError):
        extrair_json('[{"titulo": "a"}')


def test_reserva_nunca_cai_em_busca_generica(db_session, programa_flashback, monkeypatch):
    chamadas = []
    monkeypatch.setattr("app.live.router.resolver_musica_catalogada", lambda *a, **k: chamadas.append(k) or None)
    monkeypatch.setattr("app.live.router.buscar_musica", lambda *a, **k: pytest.fail("busca genérica proibida"))
    resultado, origem = _selecionar_musica_para_bloco(db_session, programa_flashback)
    assert resultado is None and origem == "reserva_flashback"
    assert len(chamadas) == 6 and all(k["somente_estudio"] for k in chamadas)


def test_flashback_exclui_samba_e_obra_fora_da_epoca(programa_flashback):
    programa_flashback.musicas_permitidas = [
        "Chico Buarque - Apesar de Você",
        "Gilberto Gil - Aquele Abraço",
        "Madonna - Like a Prayer",
    ]
    assert flashback.candidatos(programa_flashback, set(), set()) == [("Madonna", "Like a Prayer")]
    assert flashback.pedido_aprovado(programa_flashback, "Apesar de Você") is None
    programa_flashback.perfil_programacao = "musical_curado"
    assert ("Chico Buarque", "Apesar de Você") in flashback.candidatos(programa_flashback, set(), set())


@pytest.mark.parametrize("cota", ["aberta", "esgota_na_busca", "esgotada"])
def test_reserva_com_video_salvo_segundo_a_rotacao(db_session, programa_flashback, monkeypatch, cota):
    from app.config.redis_client import redis_client
    from app.live.music import _CHAVE_COTA_YOUTUBE
    from app.live.song_service import buscar_ou_criar_musica
    from app.models.musica import Musica

    programa_flashback.musicas_permitidas = [f"Artista {i} - Sem vídeo {i}" for i in range(8)] + [
        "a-ha - Take on Me", "Cher - Believe", "Queen - Under Pressure", "Madonna - Like a Prayer",
    ]
    for artista, titulo, video, titulo_video in (
        ("a-ha", "Take on Me", "clipe", "a-ha - Take on Me (Official Video)"),
        ("Cher", "Believe", "evitar", "Believe"),
        ("Queen", "Under Pressure", "antiga", "Under Pressure"),
        ("Madonna", "Like a Prayer", "recente", "Like a Prayer"),
    ):
        musica = buscar_ou_criar_musica(db_session, titulo, artista)
        musica.youtube_video_id, musica.youtube_titulo = video, titulo_video
        musica.youtube_canal = f"{artista} - Topic"
    db_session.commit()

    agora = datetime.datetime.now(datetime.timezone.utc)
    ultimas = {"under pressure": agora - datetime.timedelta(days=15), "like a prayer": agora}
    monkeypatch.setattr("app.live.router._ultimas_execucoes_da_radio", lambda *a, **k: ultimas)
    monkeypatch.setattr("app.live.router._ordenar_pela_mistura", lambda db, programa, pool, ultimas: pool)
    monkeypatch.setattr("app.live.router.random.shuffle", lambda _: None)
    chamadas = []

    def resolver(db, titulo, artista, **kwargs):
        chamadas.append(titulo)
        if cota == "esgota_na_busca":
            redis_client.set(_CHAVE_COTA_YOUTUBE, "1")
        return None

    monkeypatch.setattr("app.live.router.resolver_musica_catalogada", resolver)
    if cota == "esgotada":
        redis_client.set(_CHAVE_COTA_YOUTUBE, "1")

    musica, query = _selecionar_musica_para_bloco(db_session, programa_flashback, evitar_ids={"evitar"})

    assert (musica.video_id, musica.titulo, musica.canal, query) == (
        "antiga", "Under Pressure", "Queen", "Queen - Under Pressure",
    )
    assert len(chamadas) == {"aberta": 4, "esgota_na_busca": 1, "esgotada": 0}[cota]
    assert all(not titulo.startswith("Sem vídeo") for titulo in chamadas)  # sem ano verificado, não busca
    assert db_session.query(Musica).count() == 4


def test_rotacao_por_artista_independe_de_video(db_session, programa_flashback, monkeypatch):
    programa_flashback.musicas_permitidas = ["Madonna - Like a Prayer", "Queen - Under Pressure"]
    db_session.add(MusicaHistorico(programa_id=programa_flashback.id, titulo="Into the Groove", canal="Madonna - Topic",
                                 video_id="outro-video", query="Madonna - Into the Groove", query_normalizada="madonna", origem="auto"))
    db_session.commit()
    escolhidas = []
    def resolver(db, titulo, artista, **kwargs):
        escolhidas.append(artista)
        return MusicaEncontrada(video_id="reserva", titulo=titulo, canal=f"{artista} - Topic")
    monkeypatch.setattr("app.live.router.resolver_musica_catalogada", resolver)
    musica, _ = _selecionar_musica_para_bloco(db_session, programa_flashback)
    assert escolhidas == ["Queen"] and musica.video_id == "reserva"


def test_orcamento_por_funcao_e_sem_comentarios_extras(programa_flashback):
    assert orcamento_para("musical_curado", "identificacao", False).max_s == 12
    assert orcamento_para("musical_curado", "musica", False).max_s == 26
    assert orcamento_para("musical_curado", "comentario", False).aplicar
    programa_flashback.estrutura_blocos = ["comentario"]
    assert _tipo_proximo_bloco(programa_flashback, 5, "comentario") == "musica"
    programa_flashback.estrutura_blocos = []
    assert _tipo_proximo_bloco(programa_flashback, 0) == "abertura"
    assert _tipo_proximo_bloco(programa_flashback, 1, "abertura") == "musica"


def test_direcao_usa_grade_real_e_detecta_expressoes_saturadas(programa_flashback):
    programa_flashback.dias_semana = [0, 1, 2, 3, 4]
    memoria = NS(historico=("pista da malharia", "outra pista na malharia"))
    ctx = NS(programa=programa_flashback, memoria=memoria)
    instrucao = "\n".join(flashback.instrucao_editorial(ctx))
    assert "segunda, terça, quarta, quinta, sexta" in instrucao
    assert "Evite nesta entrada" in instrucao
    assert flashback.avisos_editoriais("Vamos para a pista!", memoria.historico)


def test_credito_inventado_nao_sobrevive_a_revisao_editorial():
    texto = "Like a Prayer teve produção de Bill Bottrell. Essa energia muda a nossa tarde!"
    resultado = flashback.restringir_fatos(texto, ("musica: Like a Prayer",), "Flashback")
    assert "Bill Bottrell" not in resultado
    assert "Essa energia" in resultado
    fato = flashback.FATOS[0][1]
    assert flashback.restringir_fatos(fato, ("musica: Like a Prayer",), "Flashback") == fato


def test_pedido_de_ouvinte_tambem_respeita_repertorio_verificado(programa_flashback):
    assert flashback.pedido_aprovado(programa_flashback, "Madonna - Like a Prayer") == ("Madonna", "Like a Prayer")
    assert flashback.pedido_aprovado(programa_flashback, "Zé Felipe - Sua Boca Mente") is None


@freeze_time("2026-11-26 15:00:00")
def test_configuracao_tem_previa_backup_e_nao_interrompe_player(db_session, account, programa_flashback,
                                                             tmp_path, monkeypatch):
    from app.live.configurar_flashback import configurar
    from app.models.canal_whatsapp import EstadoTransmissao
    from app.config.settings import settings
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    programa_flashback.perfil_programacao = "padrao"
    db_session.commit()
    assert not configurar(db_session, account.id, programa_flashback.id)["aplicado"]
    assert programa_flashback.perfil_programacao == "padrao"
    estado = EstadoTransmissao(programa_id=programa_flashback.id, ocorrencia="teste", player_id="player-teste")
    db_session.add(estado)
    db_session.commit()
    with pytest.raises(ValueError, match="player ativo"):
        configurar(db_session, account.id, programa_flashback.id, aplicar=True)
    db_session.delete(estado)
    db_session.commit()
    resultado = configurar(db_session, account.id, programa_flashback.id, aplicar=True)
    assert resultado["aplicado"] and (tmp_path / resultado["backup"]).is_file()
    assert programa_flashback.perfil_programacao == "flashback"
    assert programa_flashback.ia_pode_adicionar_blocos is False


@freeze_time("2026-11-26 15:00:00")
def test_reproducao_guarda_motivo_tempo_e_faixa_real(client, account, auth_headers, db_session, programa_flashback):
    from app.models.canal_whatsapp import BlocoReproduzido
    bloco = BlocoReproduzido(account_id=account.id, programa_id=programa_flashback.id,
        ocorrencia=f"{programa_flashback.id}:2026-11-26", token="teste", tipo="musica", musica={"titulo": "Original"})
    db_session.add(bloco)
    db_session.commit()
    url = f"/ouvintes/transmissao/blocos/{bloco.id}/eventos"
    dados = {"token": "teste", "player_id": "player-teste"}
    assert client.post(url, headers=auth_headers(account.id), json={**dados, "estado": "reproduzindo"}).status_code == 200
    resp = client.post(url, headers=auth_headers(account.id), json={**dados, "estado": "concluido", "duracao_s": 203.5,
        "motivo": "erro_150", "falhas": ["erro_150"],
        "faixas_executadas": [{"video_id": "reserva", "titulo": "Outra faixa", "canal": "Queen"}]})
    assert resp.status_code == 200
    db_session.refresh(bloco)
    assert bloco.reproducao["inicio_em"] and bloco.reproducao["fim_em"]
    assert bloco.reproducao["duracao_s"] == 203.5
    assert bloco.reproducao["motivo"] == "erro_150"
    assert bloco.musica["titulo"] == "Outra faixa"


def test_migracao_telemetria_idempotente():
    from sqlalchemy import create_engine, inspect, text
    from app.db.migrations.reproducao_20261126 import aplicar
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE blocos_reproduzidos (id INTEGER PRIMARY KEY)"))
    assert aplicar(engine)
    assert not aplicar(engine)
    assert "reproducao" in {c["name"] for c in inspect(engine).get_columns("blocos_reproduzidos")}


def test_gravacao_arquivada_respeita_conta_e_retencao(client, account, account_factory, auth_headers,
                                                   db_session, programa_flashback, tmp_path, monkeypatch):
    from app.config.settings import settings
    from app.models.gravacao_programa import GravacaoPrograma
    from app.live.gravacao import limpar_gravacoes_expiradas
    from test_live_gravacao import _webm_de_um_segundo
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    resp = client.post(f"/live/gravacao/mp3?programa_id={programa_flashback.id}", content=_webm_de_um_segundo(),
                       headers=auth_headers(account.id))
    assert resp.status_code == 200 and resp.headers["X-Gravacao-Arquivada"] == "true"
    gravacao = db_session.query(GravacaoPrograma).one()
    arquivo = tmp_path / gravacao.audio_path
    assert arquivo.is_file()
    base = f"/live/programas/{programa_flashback.id}/gravacoes"
    listado = client.get(base, headers=auth_headers(account.id)).json()
    assert len(listado) == 1 and "audio_path" not in listado[0]
    outra = account_factory(email="outra-radio@example.com")
    assert client.get(f"{base}/{gravacao.id}/audio", headers=auth_headers(outra.id)).status_code == 404
    audio = client.get(f"{base}/{gravacao.id}/audio", headers=auth_headers(account.id))
    assert audio.status_code == 200 and audio.content == resp.content
    gravacao.expira_em = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=1)
    db_session.commit()
    assert client.get(f"{base}/{gravacao.id}/audio", headers=auth_headers(account.id)).status_code == 404
    limpar_gravacoes_expiradas(db_session)
    assert not arquivo.exists() and db_session.query(GravacaoPrograma).count() == 0


def test_formato_curado_vale_para_qualquer_programa_musical(programa_flashback):
    from app.live.formatos import formato_do_programa, resolver_formato

    assert resolver_formato("flashback").id == "musical_curado"  # alias legado: nenhum dado gravado precisa migrar
    programa_flashback.perfil_programacao = "musical_curado"
    programa_flashback.musicas_permitidas = []
    assert formato_do_programa(programa_flashback).id == "musical_curado"
    assert flashback.ativo(programa_flashback)  # regras editoriais valem
    assert not flashback.repertorio_curado(programa_flashback)  # sem lista própria: busca normal, sem a reserva de 1970–1999
    assert flashback.candidatos(programa_flashback, set(), set()) == []
    programa_flashback.musicas_permitidas = ["Djavan - Oceano", "Gilberto Gil - Aquele Abraço"]
    assert flashback.repertorio_curado(programa_flashback)
    assert flashback.candidatos(programa_flashback, set(), set()) == [("Djavan", "Oceano"), ("Gilberto Gil", "Aquele Abraço")]


def test_perfil_legado_flashback_continua_com_a_reserva_de_classicos(programa_flashback):
    programa_flashback.perfil_programacao = "flashback"
    programa_flashback.musicas_permitidas = []
    assert flashback.repertorio_curado(programa_flashback)
    disponiveis = set(flashback.candidatos(programa_flashback, set(), set()))
    assert {
        ("Jorge Ben Jor", "Mas Que Nada"),
        ("Chico Buarque", "Apesar de Você"),
        ("Gilberto Gil", "Aquele Abraço"),
    } <= set(flashback.RESERVA) - disponiveis
    from app.live.classificacao import de
    assert len(disponiveis) > 100
    assert all(1970 <= int(de(a, t)["ano"]) <= 1999 for a, t in disponiveis)


def test_programa_fora_do_formato_nao_ativa_regras_nem_repertorio(programa_flashback):
    programa_flashback.perfil_programacao = "padrao"
    assert not flashback.ativo(programa_flashback) and not flashback.repertorio_curado(programa_flashback)


def test_configurar_musical_aplica_perfil_neutro_com_repertorio_proprio(db_session, account, programa_flashback):
    from app.live.configurar_musical import configurar

    programa_flashback.perfil_programacao = "padrao"
    programa_flashback.nome = "Tardes MPB"
    db_session.commit()
    resultado = configurar(db_session, account.id, programa_flashback.id, aplicar=True,
                           repertorio=["Djavan - Oceano"])
    assert resultado["aplicado"] and "musical-" in resultado["backup"]
    db_session.refresh(programa_flashback)
    assert programa_flashback.perfil_programacao == "musical_curado"
    assert programa_flashback.musicas_permitidas == ["Djavan - Oceano"]
    assert programa_flashback.pode_pesquisar is False and programa_flashback.ia_pode_adicionar_blocos is False


def test_fecho_repetido_pede_reescrita_e_frase_curta_nao_conta():
    historico = ("Depeche Mode, Enjoy the Silence. Aumenta esse volume que essa é clássica!",
                 "Billy Joel, Uptown Girl. Piano animado.")
    nova = "Eiffel 65, Blue. Aumenta esse volume que essa é clássica!"
    assert flashback.frase_de_fecho_repetida(nova, historico) == "Aumenta esse volume que essa é clássica!"
    assert flashback.avisos_editoriais(nova, historico)
    assert flashback.frase_de_fecho_repetida("Lulu Santos, Tempos Modernos. Manda ver!", ("Outra. Manda ver!",)) is None
    assert flashback.frase_de_fecho_repetida("Eiffel 65, Blue. Um refrão que gruda.", historico) is None


def test_restringir_fatos_nao_deixa_fragmento_depois_de_frase_removida():
    fala = "Depeche Mode, Enjoy the Silence. Escrita e produzida em 1990. Gore. Um refrão que não sai da cabeça!"
    resultado = flashback.restringir_fatos(fala, ("musica: Enjoy the Silence",), "Flashback")
    assert resultado == "Depeche Mode, Enjoy the Silence. Um refrão que não sai da cabeça!"


def test_reserva_sem_obras_repetidas():
    chaves = [(flashback.normalizar(a), flashback.normalizar(t)) for a, t in flashback.RESERVA]
    assert len(chaves) == len(set(chaves)) and len(chaves) >= 590  # ~um mês de programa de 2h sem repetir


def test_reserva_sem_titulos_que_o_ao_vivo_confunde():
    """Título igual ou contido em outro conta como "já tocada" e tiraria a outra obra do sorteio."""
    from app.live.music import _titulo_normalizado, titulo_ja_tocado
    from app.live import reserva_ampliada
    novas = [linha.split(" - ", 1)[1] for linha in reserva_ampliada.OBRAS.strip().splitlines()]
    usados = {_titulo_normalizado(t) for _, t in flashback.RESERVA[:-len(novas)]}
    for titulo in novas:
        assert not titulo_ja_tocado(titulo, usados), titulo
        usados.add(_titulo_normalizado(titulo))


def test_rotacao_poe_nunca_tocadas_primeiro_e_depois_a_mais_antiga():
    agora = datetime.datetime(2026, 12, 1, 12, tzinfo=datetime.timezone.utc)
    pool = [("A", "Obra Antiga"), ("B", "Obra Recente"), ("C", "Obra Inedita"), ("D", "Obra Mediana")]
    ultimas = {"obra antiga": agora - datetime.timedelta(days=20), "obra recente": agora - datetime.timedelta(days=1),
               "obra mediana": agora - datetime.timedelta(days=8)}
    for _ in range(20):  # o embaralhamento só desempata o mesmo dia
        assert [t for _, t in flashback.ordenar_por_rotacao(pool, ultimas)] == [
            "Obra Inedita", "Obra Antiga", "Obra Mediana", "Obra Recente"]


def test_rotacao_reconhece_a_obra_pelo_titulo_do_video(db_session, programa_flashback):
    agora = datetime.datetime(2026, 12, 1, 12, tzinfo=datetime.timezone.utc)
    ultimas = {"cyndi lauper girls just want to have fun": agora}
    assert flashback.ultima_execucao("Girls Just Want to Have Fun", ultimas) == agora.toordinal()
    assert flashback.ultima_execucao("Time After Time", ultimas) is None


def test_rotacao_considera_outros_programas_da_mesma_radio(db_session, programa_flashback, monkeypatch):
    """Antes só o histórico do próprio programa valia: o programa de hoje sorteava das mesmas faixas de ontem."""
    outro = Programa(radio_config_id=programa_flashback.radio_config_id, nome="Manhã", perfil_programacao="padrao",
                     horario_inicio=datetime.time(8), horario_fim=datetime.time(10))
    db_session.add(outro)
    db_session.flush()
    programa_flashback.musicas_permitidas = ["Madonna - Like a Prayer", "Queen - Under Pressure", "Cher - Believe"]
    agora = datetime.datetime.now(datetime.timezone.utc)
    for titulo, dias in (("Like a Prayer", 1), ("Under Pressure", 5)):
        db_session.add(MusicaHistorico(programa_id=outro.id, titulo=titulo, canal="x", video_id=f"v-{titulo}",
                                       query=titulo, query_normalizada=titulo.lower(), origem="auto",
                                       criado_em=agora - datetime.timedelta(days=dias)))
    db_session.commit()
    escolhidas = []

    def resolver(db, titulo, artista, **kwargs):
        escolhidas.append(titulo)
        return MusicaEncontrada(video_id="v", titulo=titulo, canal=f"{artista} - Topic")
    monkeypatch.setattr("app.live.router.resolver_musica_catalogada", resolver)
    _selecionar_musica_para_bloco(db_session, programa_flashback)
    assert escolhidas == ["Believe"]  # a única que não tocou em nenhum programa da rádio na janela


def test_unidades_do_curado_garantem_link_com_contexto():
    """Em 30/11 os anúncios saíam com 3 a 6 s ("Lulu Santos, Tempos Modernos. Manda ver!"): o mínimo de música fica
    acima disso, e o total de fala por hora cabe na faixa do formato (8 a 18 %) com o roteiro do ciclo."""
    from app.live.formatos import MUSICAL_CURADO
    u = MUSICAL_CURADO.unidades
    assert u["musica"].min_s >= 10 and u["comentario"].min_s >= 20 and u["retomada"].min_s >= 8
    por_ciclo = sum(u[b].alvo_s for b in MUSICAL_CURADO.roteiro_padrao if b in u)
    duracao_ciclo_s = MUSICAL_CURADO.roteiro_padrao.count("musica") * 4.2 * 60  # música ≈ 4 min 12 s no ar
    pct = 100 * por_ciclo / (duracao_ciclo_s + por_ciclo)
    assert MUSICAL_CURADO.faixa_fala_pct[0] <= pct <= MUSICAL_CURADO.faixa_fala_pct[1]


def test_direcao_do_anuncio_pede_link_conectado_e_nao_artista_e_titulo_soltos():
    from app.live.formatos import direcao_formato
    direcao = direcao_formato("musical_curado", "musica", False)
    assert "LINK DE RÁDIO" in direcao and "frases ligadas" in direcao
    assert "12 a 26 segundos" in direcao
    assert "Nunca devolva frases soltas" in direcao


def test_historia_inventada_sai_mesmo_sem_ano_ou_credito():
    """01/12: 'Dizem que ela nasceu numa viagem de trem' e 'a faixa que abre o disco' não constam de nenhum fato verificado."""
    texto = ("Ainda com a brisa da janela, a tarde para diante de uma casa amarela. Dizem que ela nasceu numa viagem de trem. "
             "Esta é a faixa que abre o disco, só violão e voz. Aqui vem Sobrado Amarelo, do Conjunto Maré Mansa.")
    resultado = flashback.restringir_fatos(texto, ("musica: Sobrado Amarelo",), "Tarde Serena")
    assert "nasceu" not in resultado and "abre o disco" not in resultado
    assert "Sobrado Amarelo" in resultado


def test_curado_nao_sorteia_hora_certa_a_cada_bloco():
    from app.live.formatos import MUSICAL_CURADO
    assert MUSICAL_CURADO.comportamento.hora_e_marco is False


# --- Bordões por hora e relógio piloto (plano do Flashback, itens 6 e 8) ----------------------------------

def test_bordao_chega_ao_limite_na_hora_e_expira(programa_flashback):
    from app.live import bordoes

    agora = datetime.datetime(2026, 12, 2, 15, tzinfo=datetime.timezone.utc)
    bordoes.registrar(programa_flashback.id, "Aumenta esse volume! Depois do almoço tem mais.", agora)
    assert bordoes.saturadas(programa_flashback.id, agora) == ()
    bordoes.registrar(programa_flashback.id, "Almoço bom é com música. Aumenta esse volume!", agora)
    assert bordoes.saturadas(programa_flashback.id, agora) == ("almoço", "aumenta esse volume")
    assert bordoes.saturadas(programa_flashback.id, agora + datetime.timedelta(hours=1)) == ()

    # Só a expressão motiva a reescrita (paga); a palavra solta fica na instrução do prompt.
    avisos = flashback.avisos_editoriais("Hora do almoço, aumenta esse volume.", (), ("almoço", "aumenta esse volume"))
    assert avisos == ["Reescreva sem as expressões já saturadas: aumenta esse volume"]


def test_relogio_piloto_valido_aplica_e_restaura(db_session, account, programa_flashback, tmp_path, monkeypatch):
    from app.config.settings import settings
    from app.live.configurar_flashback import configurar
    from app.live.configurar_musical import ler_relogio, restaurar

    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    relogio = ler_relogio("app/live/relogios_piloto/flashback.json")
    falas = [e for e in relogio["eventos"] if e["tipo"] not in ("musica", "intervalo")]
    assert 8 <= len(falas) <= 10
    assert len([e for e in relogio["eventos"] if e["tipo"] == "participacao"]) == 2

    resultado = configurar(db_session, account.id, programa_flashback.id, aplicar=True, relogio=relogio)
    assert "relogio_hora" in resultado["campos"] and programa_flashback.relogio_hora == relogio

    volta = restaurar(db_session, account.id, programa_flashback.id, resultado["backup"], aplicar=True)
    assert volta["aplicado"] and programa_flashback.relogio_hora is None
    with pytest.raises(ValueError):
        restaurar(db_session, account.id, programa_flashback.id, "config_backups/999/x.json")
