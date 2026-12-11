"""Integração do relógio da hora com POST /live/{rid}/programas/{pid}/proxima (F1).

Desenho em docs/melhoria-radio/f1/auditoria.md (§5.6, §5.7 e §6). Mesmo padrão de
tests/test_live_router.py: freeze_time, fakeredis do conftest e dublês por nome em app.live.router.
"""

import datetime

import pytest
from freezegun import freeze_time

from app.live.music import MusicaEncontrada
from app.models.biblioteca_audio import BibliotecaAudioItem
from app.models.musica_historico import MusicaHistorico
from app.models.patrocinador import Patrocinador
from app.models.programa import Programa
from app.models.radio_config import RadioConfig
from app.models.tema_historico import TemaHistorico

AGORA_UTC = "2026-08-10 15:00:00"  # 12:00 em São Paulo, dentro de um programa 10:00-14:00


def _url(radialista_id, programa_id):
    return f"/live/{radialista_id}/programas/{programa_id}/proxima"


@pytest.fixture()
def radialista_e_programa(db_session, account):
    radio_config = RadioConfig(account_id=account.id, timezone="America/Sao_Paulo")
    db_session.add(radio_config)
    db_session.commit()
    programa = Programa(radio_config_id=radio_config.id, nome="Programa Principal",
                        horario_inicio=datetime.time(10, 0), horario_fim=datetime.time(14, 0), estrutura_blocos=[])
    db_session.add(programa)
    db_session.commit()
    return radio_config, programa


def _wpm_da_voz() -> float:
    """Ritmo sem calibração da voz do teste: o padrão do modelo do servidor (F2, app.live.ritmo_voz.wpm_para)."""
    from app.config.settings import settings
    from app.live.orcamento import wpm_padrao

    return wpm_padrao(settings.elevenlabs_model)


def _sem_campos_novos(dados: dict) -> dict:
    return {k: v for k, v in dados.items() if k not in (
        "criado_em", "duracao_prevista_s", "relogio", "bloco_id", "bloco_token", "bloco_programa_id",
        "as_run_evento_id",  # F11: id de linha do banco, muda a cada chamada
    )}


# ---------------------------------------------------------------------------------------------
# Caracterização: sem relógio, inicio_previsto não muda nada (escrito e verde antes da mudança)
# ---------------------------------------------------------------------------------------------

def _preparar_caminho(caminho, account, radialista, programa, db_session, monkeypatch):
    monkeypatch.setattr("app.live.router.random.random", lambda: 1.0)
    monkeypatch.setattr("app.live.router.random.randint", lambda a, b: a)
    monkeypatch.setattr("app.live.router.classificar_fio_condutor", lambda _: "")
    monkeypatch.setattr("app.live.router.resumir_contexto_musica", lambda *_: "")
    monkeypatch.setattr("app.live.router._registrar_tema_em_background", lambda *a: None)
    monkeypatch.setattr("app.live.router.gerar_resposta", lambda *_: "Seguimos juntos nesta tarde de música.")
    monkeypatch.setattr("app.live.router._buscar_musica_para_bloco", lambda *_: MusicaEncontrada(
        video_id="faixa123", titulo="Clássico", canal="Artista", duracao_segundos=240,
    ))
    programa.ia_pode_adicionar_blocos = False
    corpo = {"total_falas": 1, "historico": ["musica: faixa anterior"], "incluir_audio": False}
    if caminho == "comentario":
        programa.estrutura_blocos = ["comentario"]
    elif caminho == "musica_musical":
        programa.perfil_programacao = "musical_companhia"
        corpo["total_falas"] = 2
    elif caminho == "vinheta":
        vinheta = BibliotecaAudioItem(account_id=account.id, nome="Vinheta", texto="Rádio Teste.", ativo=True,
                                      duracao_segundos=6)
        db_session.add(vinheta)
        db_session.flush()
        programa.estrutura_blocos = [f"vinheta:{vinheta.id}", "comentario"]
        corpo["total_falas"] = 0
    elif caminho == "patrocinador":
        patrocinador = Patrocinador(account_id=account.id, nome="Loja", texto="Loja Teste, perto de você.",
                                    ativo=True)
        db_session.add(patrocinador)
        db_session.flush()
        programa.estrutura_blocos = [f"patrocinador:{patrocinador.id}", "comentario"]
        corpo["total_falas"] = 0
    db_session.commit()
    return corpo


# Sem relógio, longe do fim, o horário previsto não muda a decisão. Na zona final ele passa a decidir o fechamento
# (D4 da F1, resolvida em docs/melhoria-radio/encerramento): ver tests/test_live_fechamento.py.
@pytest.mark.parametrize("caminho", ["comentario", "musica_musical", "vinheta", "patrocinador"])
def test_proxima_sem_relogio_ignora_inicio_previsto(
    caminho, client, account, auth_headers, radialista_e_programa, db_session, monkeypatch
):
    from app.config.redis_client import redis_client

    radialista, programa = radialista_e_programa
    agora = AGORA_UTC
    corpo = _preparar_caminho(caminho, account, radialista, programa, db_session, monkeypatch)
    respostas = []
    with freeze_time(agora):
        for extra in ({}, {"inicio_previsto": "2026-08-10T13:05:00-03:00"}):
            redis_client.flushall()
            db_session.query(MusicaHistorico).delete()
            db_session.query(TemaHistorico).delete()
            db_session.commit()
            resposta = client.post(_url(radialista.id, programa.id), json={**corpo, **extra},
                                   headers=auth_headers(account.id))
            assert resposta.status_code == 200, resposta.text
            respostas.append(resposta.json())
    assert _sem_campos_novos(respostas[0]) == _sem_campos_novos(respostas[1])
    esperado = {"comentario": "comentario", "musica_musical": "musica", "vinheta": "vinheta",
                "patrocinador": "patrocinador"}[caminho]
    assert respostas[0]["tipo"] == esperado
    assert respostas[1].get("relogio") is None


# ---------------------------------------------------------------------------------------------
# Integração com relógio (I1-I16)
# ---------------------------------------------------------------------------------------------

@pytest.fixture()
def com_relogio(radialista_e_programa, account, db_session, monkeypatch):
    from app.live.relogio import PRESETS

    radialista, programa = radialista_e_programa
    patrocinadores = [Patrocinador(account_id=account.id, nome=n, texto=f"{n}, perto de você.", ativo=True,
                                   tipo_conteudo="audio", audio_path=f"p/{n}.mp3", duracao_segundos=d)
                      for n, d in (("Loja Um", 30), ("Loja Dois", 20))]
    db_session.add_all(patrocinadores)
    db_session.flush()
    programa.horario_inicio, programa.horario_fim = datetime.time(12, 0), datetime.time(13, 0)
    programa.ia_pode_adicionar_blocos = False
    programa.estrutura_blocos = ["comentario", *[f"patrocinador:{p.id}" for p in patrocinadores]]
    programa.relogio_hora = PRESETS["A"].model_dump()
    db_session.commit()
    monkeypatch.setattr("app.live.router.random.random", lambda: 1.0)
    monkeypatch.setattr("app.live.router.classificar_fio_condutor", lambda _: "")
    monkeypatch.setattr("app.live.router.resumir_contexto_musica", lambda *_: "")
    monkeypatch.setattr("app.live.router._registrar_tema_em_background", lambda *a: None)
    return radialista, programa, patrocinadores


def _post(client, account, auth_headers, radialista, programa, **corpo):
    corpo.setdefault("incluir_audio", False)
    corpo.setdefault("historico", ["musica: faixa anterior"])
    corpo.setdefault("total_falas", 3)
    resposta = client.post(_url(radialista.id, programa.id), json=corpo, headers=auth_headers(account.id))
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def _marcar(programa, *chaves, radialista_tz="America/Sao_Paulo"):
    from app.live import relogio as r

    instante = datetime.datetime(2026, 11, 10, 12, 0, tzinfo=datetime.timezone(datetime.timedelta(hours=-3)))
    r.marcar_executada(programa.id, r.ocorrencia_em(programa, radialista_tz, instante), *chaves)


def _prompts(monkeypatch, *respostas):
    prompts = []
    fila = list(respostas) or ["Seguimos juntos nesta tarde."]

    def gerar(system, msg):
        prompts.append(system)
        return fila[min(len(prompts), len(fila)) - 1]

    monkeypatch.setattr("app.live.router.gerar_resposta", gerar)
    return prompts


@freeze_time("2026-11-10 15:00:05")
def test_i1_i11_inicio_previsto_aceito_ecoado_e_cliente_antigo(client, account, auth_headers, com_relogio, monkeypatch):
    radialista, programa, _ = com_relogio
    _prompts(monkeypatch, "Boa tarde, começa agora o nosso programa com muita música.")
    dados = _post(client, account, auth_headers, radialista, programa, inicio_previsto="2026-11-10T12:00:10-03:00",
                  total_falas=0, historico=[])
    assert dados["tipo"] == "abertura"
    assert dados["relogio"]["preset"] == "A"
    assert dados["relogio"]["inicio_previsto_aceito"] is True
    assert dados["relogio"]["inicio_previsto"].startswith("2026-11-10T15:00:10")
    assert (dados["relogio"]["etapa"]["tipo"], dados["relogio"]["etapa"]["hard_time"]) == ("abertura", True)
    assert dados["duracao_alvo_segundos"] == [20, 40]

    antigo = _post(client, account, auth_headers, radialista, programa, total_falas=1)
    assert antigo["relogio"]["inicio_previsto_aceito"] is False
    # F3: sem o campo, o horário sai da cadeia de blocos no servidor (o bloco anterior começa no início
    # agendado ou agora, o que vier depois), não mais de agora.
    assert antigo["relogio"]["origem_instante"] == "estimado"
    esperado = datetime.datetime(2026, 11, 10, 15, 0, 5, tzinfo=datetime.timezone.utc) + datetime.timedelta(
        seconds=(dados["pausa_antes_ms"] or 0) / 1000 + dados["duracao_prevista_s"])
    assert datetime.datetime.fromisoformat(antigo["relogio"]["inicio_previsto"].replace("Z", "+00:00")) == esperado


@freeze_time("2026-11-10 15:10:00")
def test_i2_sem_espaco_nao_chama_o_llm(client, account, auth_headers, com_relogio, monkeypatch):
    from unittest.mock import Mock

    radialista, programa, patrocinadores = com_relogio
    gerar = Mock(side_effect=AssertionError("sem espaço para fala"))
    monkeypatch.setattr("app.live.router.gerar_resposta", gerar)
    monkeypatch.setattr("app.live.router._selecionar_musica_para_bloco", lambda *a, **k: (MusicaEncontrada(
        video_id="f1", titulo="Faixa Curta", canal="Banda", duracao_segundos=200), "q"))
    _marcar(programa, "0:0:fala:abertura", "0:720")
    musica = _post(client, account, auth_headers, radialista, programa, inicio_previsto="2026-11-10T12:10:00-03:00")
    assert (musica["tipo"], musica["fala"], musica["video_id"]) == ("musica", "", "f1")
    assert musica["relogio"]["acao"] == "musica"
    assert musica["duracao_prevista_s"] == 200

    _marcar(programa, "0:755:reserva", "0:755:preenchimento")
    adiantado = _post(client, account, auth_headers, radialista, programa,
                      inicio_previsto="2026-11-10T12:23:00-03:00")
    assert adiantado["tipo"] == "patrocinador" and adiantado["patrocinador_id"] == patrocinadores[0].id
    assert adiantado["relogio"]["acao"] == "adiantamento"
    assert adiantado["duracao_prevista_s"] == 30
    gerar.assert_not_called()


@freeze_time("2026-11-10 15:12:00")
def test_i3_pouco_espaco_reduz_o_orcamento(client, account, auth_headers, com_relogio, db_session, monkeypatch):
    from app.live.relogio import RelogioHora

    radialista, programa, _ = com_relogio
    eventos, inicio = [], 0
    for tipo, duracao, natureza, hard in (("abertura", 40, "obrigatorio", True), ("musica", 680, "ajustavel", False),
                                          ("link", 35, "ajustavel", False), ("intervalo", 180, "obrigatorio", True),
                                          ("musica", 2635, "ajustavel", False), ("passagem", 30, "obrigatorio", True)):
        eventos.append({"inicio_s": inicio, "duracao_s": duracao, "tipo": tipo, "natureza": natureza, "hard_time": hard})
        inicio += duracao
    programa.relogio_hora = RelogioHora.model_validate({"eventos": eventos}).model_dump()
    db_session.commit()
    _marcar(programa, "0:0:fala:abertura")
    prompts = _prompts(monkeypatch, "Uma dica rápida antes do intervalo.")
    dados = _post(client, account, auth_headers, radialista, programa, inicio_previsto="2026-11-10T12:12:17-03:00")
    assert (dados["tipo"], dados["duracao_alvo_segundos"]) == ("comentario", [10, 18])
    assert dados["relogio"]["acao"] == "fala_reduzida"
    assert f"Meta: 10 a 18 segundos, no máximo {int(18 * _wpm_da_voz() // 60)} palavras" in prompts[0]


@freeze_time("2026-11-10 15:52:00")  # 12:52: sem relógio, ainda faltariam 8 min
def test_i4_encerramento_decidido_pelo_horario_previsto(client, account, auth_headers, com_relogio, monkeypatch):
    radialista, programa, _ = com_relogio
    _prompts(monkeypatch, "Obrigado pela companhia nesta tarde.")
    dados = _post(client, account, auth_headers, radialista, programa, inicio_previsto="2026-11-10T12:59:35-03:00")
    assert dados["tipo"] == "encerramento"
    assert dados["duracao_alvo_segundos"] == [15, 25]
    assert dados["relogio"]["acao"] == "encerramento"


@freeze_time("2026-11-10 15:15:00")
def test_i5_debate_estourou_gera_fechamento_curto(client, account, auth_headers, com_relogio, db_session, monkeypatch):
    from app.live.relogio import PRESETS

    radialista, programa, _ = com_relogio
    programa.relogio_hora = PRESETS["C"].model_dump()
    db_session.commit()
    _marcar(programa, "0:0:fala:abertura")
    prompts = _prompts(monkeypatch, "Fica a dica: devagar se vai longe.")
    dados = _post(client, account, auth_headers, radialista, programa, inicio_previsto="2026-11-10T12:15:48-03:00",
                  historico=["comentario: falávamos de hábitos simples"])
    assert dados["relogio"]["acao"] == "fechamento_curto"
    assert dados["duracao_alvo_segundos"] == [6, 12]
    assert "Feche o assunto em andamento" in prompts[0]


@freeze_time("2026-11-10 15:12:00")
def test_i6_i15_revisao_por_orcamento_no_formato_padrao(client, account, auth_headers, com_relogio, monkeypatch):
    radialista, programa, _ = com_relogio
    _marcar(programa, "0:0:fala:abertura")
    curta = "Um assunto rápido entre as músicas desta tarde."
    prompts = _prompts(monkeypatch, "Uma conversa longa sobre a tarde. " * 20, curta)
    dados = _post(client, account, auth_headers, radialista, programa, inicio_previsto="2026-11-10T12:12:00-03:00")
    assert (dados["tipo"], dados["fala"], dados["duracao_alvo_segundos"]) == ("comentario", curta, [10, 35])
    assert len(prompts) == 2
    assert f"Reescreva com no máximo {int(35 * _wpm_da_voz() // 60)} palavras" in prompts[1]
    assert "4 a 6 frases" not in prompts[0] and "em loop" not in prompts[0]
    assert "Não cite nem prometa música específica" in prompts[0]


@freeze_time("2026-11-10 15:10:00")
def test_i7_teto_de_musica_so_com_relogio_e_faixa_longa_nao_registrada(
    client, account, auth_headers, com_relogio, db_session, monkeypatch
):
    from app.live.router import _historico_musicas

    radialista, programa, _ = com_relogio
    _prompts(monkeypatch, "Você está na rádio, a tarde segue.")
    chamadas = []

    def selecionar(db, prog, rotulo=None, **kwargs):
        chamadas.append(kwargs)
        return MusicaEncontrada(video_id=f"longa{len(chamadas)}", titulo=f"Longa {len(chamadas)}", canal="Banda",
                                duracao_segundos=900), "q"

    monkeypatch.setattr("app.live.router._selecionar_musica_para_bloco", selecionar)
    _marcar(programa, "0:0:fala:abertura", "0:720")
    dados = _post(client, account, auth_headers, radialista, programa, inicio_previsto="2026-11-10T12:20:00-03:00")
    assert len(chamadas) == 3 and all(c["duracao_max_s"] == 243 for c in chamadas)
    assert chamadas[-1]["evitar_ids"] == {"longa1", "longa2", "longa3"}  # a rejeitada não volta
    assert _historico_musicas(programa.id)[0] == set()
    assert dados["video_id"] is None and dados["relogio"]["acao"] == "reserva"

    espiao = []
    monkeypatch.setattr("app.live.router._buscar_musica_para_bloco",
                        lambda db, prog, tipo=None, **kw: espiao.append(kw) or None)
    programa.relogio_hora = None
    programa.estrutura_blocos = ["musica"]
    db_session.commit()
    _post(client, account, auth_headers, radialista, programa)
    assert espiao == [{}]


def _configurar_relogio_curado(db_session, account, programa, etapas, com_vinheta=True):
    from app.live.relogio import RelogioHora

    eventos, inicio = [], 0
    for tipo, duracao in etapas:
        eventos.append({"tipo": tipo, "inicio_s": inicio, "duracao_s": duracao, "natureza": "ajustavel"})
        inicio += duracao
    programa.relogio_hora = RelogioHora.model_validate({"eventos": eventos}).model_dump()
    programa.perfil_programacao = "flashback"
    vinheta = None
    if com_vinheta:
        vinheta = BibliotecaAudioItem(account_id=account.id, programa_id=programa.id, nome="Vinheta de passagem",
                                      texto="Rádio Teste.", ativo=True, papel="passagem",
                                      audio_path="passagem.mp3", duracao_segundos=6)
        db_session.add(vinheta)
    db_session.commit()
    return vinheta


@freeze_time("2026-11-10 15:00:10")
@pytest.mark.parametrize("com_cota", [True, False])
def test_reserva_percorre_os_salvos_ate_faixa_que_cabe_no_relogio(
    client, account, auth_headers, com_relogio, db_session, monkeypatch, com_cota,
):
    from unittest.mock import Mock

    from app.config.redis_client import redis_client
    from app.live.music import _CHAVE_COTA_YOUTUBE
    from app.live.song_service import buscar_ou_criar_musica

    radialista, programa, _ = com_relogio
    _configurar_relogio_curado(db_session, account, programa, [
        ("musica", 400), ("passagem", 30), ("musica", 3170),
    ])
    relogio = programa.relogio_hora
    relogio = {**relogio, "eventos": [relogio["eventos"][0], {**relogio["eventos"][1], "hard_time": True},
                                     relogio["eventos"][2]]}
    programa.relogio_hora = relogio
    faixas = [
        ("ABBA", "Dancing Queen", 450), ("Queen", "Under Pressure", 450),
        ("Madonna", "Like a Prayer", 450), ("Cher", "Believe", 450),
        ("Donna Summer", "Hot Stuff", 220), ("a-ha", "Take on Me", 450),
        ("Cyndi Lauper", "Time After Time", 250),
    ]
    programa.musicas_permitidas = [f"Artista {i} - Sem vídeo {i}" for i in range(6)] + [
        f"{artista} - {titulo}" for artista, titulo, _ in faixas
    ]
    for i, (artista, titulo, duracao) in enumerate(faixas):
        faixa = buscar_ou_criar_musica(db_session, titulo, artista)
        faixa.youtube_video_id, faixa.youtube_titulo = f"video-{i}", titulo
        faixa.youtube_canal, faixa.duracao_segundos = f"{artista} - Topic", duracao
    db_session.commit()
    # A primeira faixa que não deixa sobra proibida cabe pelo corte final que já está no cache.
    redis_client.set("cache:musica_cortes:video-5", '{"inicio": 0, "fim": 252}')
    if not com_cota:
        redis_client.set(_CHAVE_COTA_YOUTUBE, "1")

    resolver = Mock(return_value=None)
    monkeypatch.setattr("app.live.router.resolver_musica_catalogada", resolver)
    monkeypatch.setattr("app.live.router.buscar_musica", Mock(side_effect=AssertionError("busca genérica")))
    monkeypatch.setattr("app.live.router.random.shuffle", lambda _: None)
    monkeypatch.setattr("app.live.router._ordenar_pela_mistura", lambda db, programa, pool, ultimas: pool)
    monkeypatch.setattr("app.live.router.duracoes_faixas", lambda candidatas: [None] * len(candidatas))
    monkeypatch.setattr("app.live.audio_analysis._analisar", Mock(side_effect=AssertionError("analisa durante reserva")))

    dados = _post(client, account, auth_headers, radialista, programa, inicio_previsto="2026-11-10T12:00:10-03:00")

    assert (dados["tipo"], dados["video_id"], dados["duracao_prevista_s"]) == ("musica", "video-5", 252)
    # Obras sem metadados de período são rejeitadas antes de consumir buscas externas.
    assert resolver.call_count == (1 if com_cota else 0)
    assert [m.video_id for m in db_session.query(MusicaHistorico).all()] == ["video-5"]


@freeze_time("2026-11-10 15:00:10")
def test_curado_sem_relogio_pula_musica_indisponivel_ate_vinheta_e_avanca(
    client, account, auth_headers, com_relogio, db_session, monkeypatch,
):
    radialista, programa, patrocinadores = com_relogio
    programa.relogio_hora = None
    programa.perfil_programacao = "flashback"
    vinheta = BibliotecaAudioItem(account_id=account.id, programa_id=programa.id, nome="Passagem",
                                  ativo=True, papel="passagem", audio_path="passagem.mp3", duracao_segundos=6)
    db_session.add(vinheta)
    db_session.flush()
    programa.estrutura_blocos = ["musica", "vinheta:9999", f"vinheta:{vinheta.id}",
                                 f"patrocinador:{patrocinadores[0].id}"]
    db_session.commit()
    monkeypatch.setattr("app.live.router._buscar_musica_para_bloco", lambda *a, **k: None)
    prompts = _prompts(monkeypatch)

    dados = _post(client, account, auth_headers, radialista, programa, total_falas=0, historico=["abertura: Olá"])
    assert (dados["tipo"], dados["vinheta_id"], dados["passos_roteiro"], dados["video_id"]) == (
        "vinheta", vinheta.id, 3, None,
    )
    seguinte = _post(client, account, auth_headers, radialista, programa, total_falas=dados["passos_roteiro"],
                     historico=["abertura: Olá", "vinheta: Rádio Teste."])
    assert seguinte["patrocinador_id"] == patrocinadores[0].id
    assert prompts == []


@freeze_time("2026-11-10 15:00:10")
@pytest.mark.parametrize("tipo", ["musica", "identificacao"])
def test_curado_sem_relogio_entrega_pausa_sem_vinheta(
    client, account, auth_headers, com_relogio, db_session, monkeypatch, tipo,
):
    radialista, programa, patrocinadores = com_relogio
    programa.relogio_hora = None
    programa.perfil_programacao = "flashback"
    programa.estrutura_blocos = [tipo, f"patrocinador:{patrocinadores[0].id}"]
    db_session.commit()
    monkeypatch.setattr("app.live.router._buscar_musica_para_bloco", lambda *a, **k: None)
    prompts = _prompts(monkeypatch)
    historico = ["abertura: Primeira fala", "musica: Anúncio sem faixa"]

    dados = _post(client, account, auth_headers, radialista, programa, total_falas=2, historico=historico)
    assert (dados["tipo"], dados["fala"], dados["pausa_antes_ms"], dados["passos_roteiro"]) == ("pausa", "", 5000, 1)
    seguinte = _post(client, account, auth_headers, radialista, programa, total_falas=2 + dados["passos_roteiro"],
                     historico=[*historico, "pausa: "])
    assert seguinte["patrocinador_id"] == patrocinadores[0].id
    assert prompts == []


@freeze_time("2026-11-10 15:00:10")
def test_musica_sem_faixa_percorre_cadeia_ate_vinheta_e_avanca(
    client, account, auth_headers, com_relogio, db_session, monkeypatch,
):
    from unittest.mock import Mock

    radialista, programa, _ = com_relogio
    vinheta = _configurar_relogio_curado(db_session, account, programa, [
        ("musica", 160), ("musica", 100), ("participacao", 10),
        *(("musica", 260), ("participacao", 10)) * 2, ("musica", 260), ("passagem", 30), ("musica", 2500),
    ])
    gerar = Mock(side_effect=AssertionError("o fallback para vinheta não deve gerar locução"))
    monkeypatch.setattr("app.live.router.gerar_resposta", gerar)
    buscas = []

    def buscar(db, programa, tipo, *, plano_relogio):
        buscas.append(plano_relogio.etapa.chave)
        if plano_relogio.etapa.chave == "0:1100":
            return MusicaEncontrada(video_id="faixa-seguinte", titulo="Faixa", canal="Artista", duracao_segundos=190)
        return None

    monkeypatch.setattr("app.live.router._buscar_musica_para_bloco", buscar)
    dados = _post(client, account, auth_headers, radialista, programa, inicio_previsto="2026-11-10T12:00:10-03:00")
    assert (dados["tipo"], dados["vinheta_id"], dados["video_id"]) == ("vinheta", vinheta.id, None)
    assert buscas == ["0:0", "0:270", "0:540", "0:810"]
    assert {*buscas, "0:160"}.issubset(dados["relogio"]["puladas"])

    seguinte = _post(client, account, auth_headers, radialista, programa, inicio_previsto="2026-11-10T12:00:16-03:00",
                     historico=["comentario: Antes da música", "vinheta: Rádio Teste."])
    assert (seguinte["tipo"], seguinte["video_id"], buscas[-1]) == ("musica", "faixa-seguinte", "0:1100")
    gerar.assert_not_called()


@freeze_time("2026-11-10 15:00:10")
def test_pedido_e_reserva_sem_faixa_entregam_vinheta_sem_anuncio(
    client, account, auth_headers, com_relogio, db_session, monkeypatch,
):
    from unittest.mock import Mock

    from app.models.fila_ao_vivo import FilaAoVivo

    radialista, programa, _ = com_relogio
    vinheta = _configurar_relogio_curado(db_session, account, programa, [
        ("musica", 300), ("passagem", 30), ("musica", 3270),
    ])
    programa.musicas_permitidas = ["Cher - Believe"]
    pedido = FilaAoVivo(radio_config_id=radialista.id, tipo="musica", telefone="5511", nome="Ouvinte",
                        mensagem_usuario="Pode tocar Believe?", musica_query="Cher - Believe")
    db_session.add(pedido)
    db_session.commit()
    buscar_pedido = Mock(return_value=None)
    buscar_reserva = Mock(return_value=None)
    gerar = Mock(side_effect=AssertionError("o fallback para vinheta não deve anunciar o pedido"))
    monkeypatch.setattr("app.live.router.buscar_musica", buscar_pedido)
    monkeypatch.setattr("app.live.router._buscar_musica_para_bloco", buscar_reserva)
    monkeypatch.setattr("app.live.router.gerar_resposta", gerar)

    dados = _post(client, account, auth_headers, radialista, programa, inicio_previsto="2026-11-10T12:00:10-03:00")

    assert (dados["tipo"], dados["vinheta_id"], dados["video_id"]) == ("vinheta", vinheta.id, None)
    assert "0:0" in dados["relogio"]["puladas"]
    buscar_pedido.assert_called_once()
    buscar_reserva.assert_called_once()
    gerar.assert_not_called()
    db_session.refresh(pedido)
    assert pedido.estado == "nao_atendido"


@freeze_time("2026-11-10 15:00:10")
@pytest.mark.parametrize("com_vinheta", [True, False])
def test_curado_interrompe_a_terceira_fala_sem_musica(
    client, account, auth_headers, com_relogio, db_session, monkeypatch, com_vinheta,
):
    radialista, programa, _ = com_relogio
    vinheta = _configurar_relogio_curado(db_session, account, programa, [("link", 60), ("musica", 3540)], com_vinheta)
    prompts = _prompts(monkeypatch)

    dados = _post(client, account, auth_headers, radialista, programa, inicio_previsto="2026-11-10T12:00:10-03:00",
                  historico=["comentario: Primeira fala", "vinheta: Rádio Teste.", "musica: Anúncio sem faixa"])

    assert dados["tipo"] == ("vinheta" if com_vinheta else "pausa")
    assert dados["relogio"]["acao"] == "reserva"
    assert prompts == []
    if vinheta is not None:
        assert dados["vinheta_id"] == vinheta.id
    else:
        assert (dados["fala"], dados["pausa_antes_ms"], dados["audio_status"]) == ("", 5000, "nao_aplicavel")


def _relogio_com_hora_marcada(db_session, account, programa, etapas, marcada=1):
    _configurar_relogio_curado(db_session, account, programa, etapas)
    eventos = [dict(e) for e in programa.relogio_hora["eventos"]]
    eventos[marcada]["hard_time"] = True
    programa.relogio_hora = {**programa.relogio_hora, "eventos": eventos}
    db_session.commit()


def _blocos_sem_faixa(client, account, auth_headers, radialista, programa, segundos):
    historico, blocos = ["musica: [Música(s) tocada(s) nesse bloco: Música - Artista]"], []
    for segundo in segundos:
        dados = _post(client, account, auth_headers, radialista, programa, historico=historico[-8:],
                      inicio_previsto=f"2026-11-10T12:{segundo // 60:02}:{segundo % 60:02}-03:00")
        historico.append(f"{dados['tipo']}: {dados['fala']}")
        blocos.append(dados)
    return blocos


@freeze_time("2026-11-10 15:00:10")
@pytest.mark.parametrize("compromisso", ["intervalo", "participacao"])
def test_curado_sem_faixa_perto_da_hora_marcada_nao_repete_a_passagem_ate_ela(
    client, account, auth_headers, com_relogio, db_session, monkeypatch, compromisso,
):
    radialista, programa, _ = com_relogio
    _relogio_com_hora_marcada(db_session, account, programa,
                              [("musica", 150), (compromisso, 40), ("musica", 3410)])
    monkeypatch.setattr("app.live.router._buscar_musica_para_bloco", lambda *a, **k: None)
    _prompts(monkeypatch)

    # Aos 70 s faltam 80 s para a hora marcada, dentro do adiantamento permitido (90 s).
    blocos = _blocos_sem_faixa(client, account, auth_headers, radialista, programa, (10, 16, 70))

    assert blocos[0]["tipo"] == "vinheta"
    assert blocos[2]["tipo"] != "vinheta"
    assert blocos[2]["relogio"]["acao"] in ("adiantamento", "intervalo")


@freeze_time("2026-11-10 15:00:10")
@pytest.mark.parametrize("compromisso", ["intervalo", "participacao", None])
def test_curado_sem_faixa_nao_antecipa_a_hora_marcada_em_minutos(
    client, account, auth_headers, com_relogio, db_session, monkeypatch, compromisso,
):
    """None = o compromisso é o próprio encerramento do programa."""
    radialista, programa, _ = com_relogio
    if compromisso is None:
        _configurar_relogio_curado(db_session, account, programa, [("musica", 3600)])
    else:
        _relogio_com_hora_marcada(db_session, account, programa,
                                  [("musica", 600), (compromisso, 60), ("musica", 2940)])
    buscas = []
    monkeypatch.setattr("app.live.router._buscar_musica_para_bloco", lambda *a, **k: buscas.append(1))
    prompts = _prompts(monkeypatch)

    blocos = _blocos_sem_faixa(client, account, auth_headers, radialista, programa, (10, 16, 22, 28))

    # No máximo as duas passagens da reserva; depois a cama segura até a faixa ou a hora marcada.
    tipos = [b["tipo"] for b in blocos]
    assert tipos[0] == "vinheta" and set(tipos) == {"vinheta", "pausa"} and tipos[-2:] == ["pausa", "pausa"]
    assert blocos[-1]["pausa_antes_ms"] == 5000
    assert len(buscas) == 4  # continua procurando faixa enquanto segura a hora marcada
    assert prompts == []


@freeze_time("2026-11-10 15:00:10")
def test_curado_com_sobra_curta_para_musica_segue_a_fala_planejada(
    client, account, auth_headers, com_relogio, db_session, monkeypatch,
):
    """Sobra menor que uma faixa é andamento normal da grade: não vira passagem antes da fala."""
    radialista, programa, _ = com_relogio
    _configurar_relogio_curado(db_session, account, programa, [("musica", 130), ("link", 60), ("musica", 3410)])
    monkeypatch.setattr("app.live.router._buscar_musica_para_bloco", lambda *a, **k: None)
    _prompts(monkeypatch)

    dados = _post(client, account, auth_headers, radialista, programa, inicio_previsto="2026-11-10T12:00:10-03:00")

    assert (dados["tipo"], bool(dados["fala"])) == ("comentario", True)


@freeze_time("2026-11-10 15:24:00")
def test_i8_intervalo_toca_os_patrocinadores_e_segue(client, account, auth_headers, com_relogio, monkeypatch):
    radialista, programa, patrocinadores = com_relogio
    _prompts(monkeypatch, "E voltamos com você, mande sua mensagem.")
    tipos = []
    for previsto in ("12:24:00", "12:24:30", "12:24:50"):
        dados = _post(client, account, auth_headers, radialista, programa,
                      inicio_previsto=f"2026-11-10T{previsto}-03:00")
        tipos.append((dados["tipo"], dados.get("patrocinador_id"), dados["relogio"]["etapa"]["tipo"]))
    assert tipos == [("patrocinador", patrocinadores[0].id, "intervalo"),
                     ("patrocinador", patrocinadores[1].id, "intervalo"),
                     ("chamada_ouvinte", None, "retorno")]


@freeze_time("2026-11-10 15:00:00")
def test_i9_vinheta_de_abertura_e_depois_abertura_primeira(
    client, account, auth_headers, com_relogio, db_session, monkeypatch
):
    from app.live.router import _fio_condutor

    radialista, programa, _ = com_relogio
    programa.horario_fim = datetime.time(14, 0)
    vinheta = BibliotecaAudioItem(account_id=account.id, nome="Abertura", programa_id=programa.id, papel="abertura",
                                  texto="Rádio Teste.", audio_path="v/a.mp3", duracao_segundos=8, ativo=True)
    db_session.add(vinheta)
    db_session.commit()
    monkeypatch.setattr("app.live.router.classificar_fio_condutor", lambda _: "será que hoje chove?")
    prompts = _prompts(monkeypatch, "Boa tarde! Será que hoje chove? Fica com a gente.")
    primeira = _post(client, account, auth_headers, radialista, programa, total_falas=0, historico=[],
                     inicio_previsto="2026-11-10T12:00:00-03:00")
    assert (primeira["tipo"], primeira["vinheta_id"], primeira["duracao_prevista_s"]) == ("vinheta", vinheta.id, 8)
    abertura = _post(client, account, auth_headers, radialista, programa, total_falas=1, historico=["vinheta: Rádio"],
                     inicio_previsto="2026-11-10T12:00:08-03:00")
    assert (abertura["tipo"], abertura["duracao_alvo_segundos"]) == ("abertura", [20, 32])
    assert "pequena pergunta ou expectativa" in prompts[0]
    assert _fio_condutor(programa.id) == "será que hoje chove?"
    with freeze_time("2026-11-10 16:00:00"):
        retomada = _post(client, account, auth_headers, radialista, programa,
                         inicio_previsto="2026-11-10T13:00:01-03:00")
    assert (retomada["tipo"], retomada["relogio"]["hora"]) == ("retomada", 1)


@freeze_time("2026-11-10 15:12:00")
def test_i12_horario_alem_de_30_min_e_ignorado(client, account, auth_headers, com_relogio, monkeypatch):
    radialista, programa, _ = com_relogio
    _prompts(monkeypatch, "Seguimos juntos.")
    _marcar(programa, "0:0:fala:abertura")
    dados = _post(client, account, auth_headers, radialista, programa, inicio_previsto="2026-11-10T12:43:00-03:00")
    assert dados["relogio"]["inicio_previsto_aceito"] is False
    assert dados["relogio"]["inicio_previsto"].startswith("2026-11-10T15:12:00")
    assert dados["relogio"]["etapa"]["tipo"] == "link"


@freeze_time(AGORA_UTC)
def test_i13_i14_duracao_prevista_em_todos_e_relogio_invalido_cai_no_caminho_atual(
    client, account, auth_headers, radialista_e_programa, db_session, monkeypatch
):
    radialista, programa = radialista_e_programa
    programa.estrutura_blocos = ["comentario"]
    programa.ia_pode_adicionar_blocos = False
    programa.relogio_hora = {"versao": 1, "eventos": [{"inicio_s": 0, "duracao_s": 10, "tipo": "musica",
                                                       "natureza": "ajustavel"}]}
    db_session.commit()
    monkeypatch.setattr("app.live.router.random.random", lambda: 1.0)
    monkeypatch.setattr("app.live.router._registrar_tema_em_background", lambda *a: None)
    _prompts(monkeypatch, "Uma duas três quatro cinco seis sete oito nove dez onze doze treze catorze quinze.")
    dados = _post(client, account, auth_headers, radialista, programa, inicio_previsto="2026-08-10T12:05:00-03:00")
    assert dados["tipo"] == "comentario" and dados["relogio"] is None
    assert dados["duracao_prevista_s"] == round(15 / _wpm_da_voz() * 60, 2)


def test_i16_prompt_mostra_a_hora_prevista(account, radialista_e_programa, monkeypatch):
    from app.llm.prompt_builder import montar_system_prompt

    radialista, programa = radialista_e_programa
    monkeypatch.setattr("app.llm.prompt_builder.obter_clima_atual", lambda *_: None)
    previsto = datetime.datetime(2026, 11, 10, 16, 45, tzinfo=datetime.timezone.utc)
    with freeze_time("2026-11-10 16:20:00"):
        assert "13:45" in montar_system_prompt(account, radialista, programa, agora=previsto)
        assert "13:20" in montar_system_prompt(account, radialista, programa)


PECA_ESTOURO = "O papo rendeu, e a gente segue na próxima."


@freeze_time("2026-11-10 15:15:48")
@pytest.mark.parametrize("texto_peca,usa_peca", [
    (PECA_ESTOURO, True),
    ("Esta peça de reserva é longa demais para caber no fechamento curto do relógio, " * 3, False),
])
def test_f11_estouro_usa_a_peca_aprovada_que_cabe_sem_chamar_o_llm(
    client, account, auth_headers, com_relogio, db_session, monkeypatch, texto_peca, usa_peca
):
    """F11 (item 3): no "debate estourou" a peça de reserva "estouro" aprovada fecha o assunto, se couber no
    orçamento do fechamento curto (texto aprovado não é cortado). Sem peça que caiba, o LLM fecha como antes."""
    from app.live.relogio import PRESETS

    radialista, programa, _ = com_relogio
    programa.relogio_hora = PRESETS["C"].model_dump()
    programa.pecas_reserva = [{"id": 5, "tipo": "estouro", "texto": texto_peca.strip(), "aprovada": True}]
    db_session.commit()
    _marcar(programa, "0:0:fala:abertura")
    prompts = _prompts(monkeypatch, "Fica a dica: devagar se vai longe.")
    dados = _post(client, account, auth_headers, radialista, programa, inicio_previsto="2026-11-10T12:15:48-03:00",
                  historico=["comentario: falávamos de hábitos simples"])
    assert dados["relogio"]["acao"] == "fechamento_curto"
    if usa_peca:
        assert dados["fala"] == PECA_ESTOURO
        assert prompts == []
    else:
        assert dados["fala"] == "Fica a dica: devagar se vai longe."
        assert len(prompts) == 1
