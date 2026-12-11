"""Plano do Flashback: relatório da edição, mistura por década/origem e conferência do catálogo."""
import datetime

from app.live import classificacao
from app.live.relatorio_edicao import relatorio
from app.models.canal_whatsapp import BlocoReproduzido
from app.models.musica import Musica
from app.models.programa import Programa
from app.live.validar_catalogo import conferir
from app.models.radio_config import RadioConfig

TABELA = {
    classificacao.chave(a, t): {"decada": d, "origem": o}
    for a, t, d, o in [("A", "um", "1980", "internacional"), ("B", "dois", "1990", "nacional"),
                       ("C", "tres", "1970", "internacional"), ("D", "quatro", "1980", "nacional")]
}


def test_mistura_traz_primeiro_a_decada_e_a_origem_em_falta(monkeypatch):
    monkeypatch.setattr(classificacao, "tabela", lambda: TABELA)
    pool = [("B", "dois"), ("C", "tres"), ("D", "quatro"), ("A", "um")]
    assert classificacao.ordenar_por_mistura(pool, [])[0] == ("D", "quatro")          # anos 80 e nacional
    depois = classificacao.ordenar_por_mistura(pool, [("D", "quatro"), ("D", "quatro")])
    assert depois[0] in (("B", "dois"), ("C", "tres"))                                # outra década
    sem_ficha = [("X", "x"), ("B", "dois")]
    assert classificacao.ordenar_por_mistura(sem_ficha, [])[0] == ("X", "x")
    assert any(a.startswith("década 1980") for a in classificacao.desvios([("B", "dois")]))


def _programa(db, account):
    radio = RadioConfig(account_id=account.id, timezone="America/Sao_Paulo")
    db.add(radio)
    db.flush()
    p = Programa(radio_config_id=radio.id, nome="Flashback", horario_inicio=datetime.time(12),
                 horario_fim=datetime.time(14), estrutura_blocos=[])
    db.add(p)
    db.commit()
    return p


def test_relatorio_reconhece_vinheta_sem_texto_pelo_as_run(db_session, account):
    from app.models.as_run_evento import AsRunEvento
    programa = _programa(db_session, account)
    evento = AsRunEvento(account_id=account.id, programa_id=programa.id, tipo="vinheta",
                         ordem=1, texto="", vinheta_id=31, status="confirmado")
    db_session.add(evento)
    db_session.flush()
    db_session.add(BlocoReproduzido(account_id=account.id, programa_id=programa.id,
        ocorrencia=f"{programa.id}:2026-12-10", token="vinheta", tipo="vinheta", fala="", estado="concluido",
        reproducao={"as_run_evento_id": evento.id, "inicio_em": "2026-12-10T15:00:00+00:00",
                    "fim_em": "2026-12-10T15:00:20+00:00"}))
    db_session.commit()
    resultado = relatorio(db_session, programa, datetime.date(2026, 12, 10), "America/Sao_Paulo")
    assert resultado["vinhetas_distintas"] == 1


def test_relatorio_conta_so_o_que_foi_ao_ar(db_session, account):
    programa = _programa(db_session, account)
    data = datetime.date(2026, 12, 2)

    def bloco(numero, estado, fala, reproducao, musica=None):
        db_session.add(BlocoReproduzido(
            account_id=account.id, programa_id=programa.id, ocorrencia=f"{programa.id}:{data}", token=str(numero),
            tipo="musica" if musica else "comentario", fala=fala, estado=estado, reproducao=reproducao,
            musica=musica or {}))

    def tocou(hora, **extra):
        return {"inicio_em": f"2026-12-02T{hora}:00+00:00", "fim_em": f"2026-12-02T{hora}:30+00:00", **extra}

    bloco(1, "concluido", "Depois do almoço, obrigado pela mensagem!", tocou(
        "15:00", cama="Cama synthwave própria", silencios=[{"antes": "voz", "ms": 900}, {"antes": "voz", "ms": 100}]))
    bloco(2, "concluido", "", tocou("15:01", anuncio_divergente=True, tentativas=[
        {"titulo": "One", "resultado": "falhou", "motivo": "erro_150", "substituta": False},
        {"titulo": "Africa", "resultado": "concluida", "substituta": True, "tipo_final": "fade"}]),
          {"planejadas": [{"video_id": "v2", "titulo": "Africa", "canal": "Toto"}],
           "executadas": [{"video_id": "v2", "titulo": "Africa"}]})
    bloco(3, "concluido", "", tocou("15:10"), {"executadas": [{"video_id": "v3", "titulo": "Rosanna", "canal": "Toto"}]})
    bloco(4, "cancelado", "Fala descartada, depois.", {"motivo": "preparo_descartado"})
    bloco(5, "concluido", "Teste depois do expediente.", tocou("20:20"))   # 17h20 locais: fora do horário
    db_session.commit()

    r = relatorio(db_session, programa, data, "America/Sao_Paulo")
    assert r["blocos"] == {"concluido": 4, "cancelado": 1} and r["fora_do_horario"] == 1
    assert r["falas_no_ar"] == 1 and r["musicas_executadas"] == 2 and r["substitutas"] == 1
    assert r["falhas_de_faixa"] == ["One: erro_150"] and len(r["anuncios_divergentes"]) == 1
    assert r["falas_agradecendo_sem_pedido"] == ["Depois do almoço, obrigado pela mensagem!"]
    assert r["repeticoes"] == {"depois": 1, "almoço": 1, "aumenta esse volume": 0}
    assert r["artista_repetido_cedo"] == ["Toto - Rosanna: 9 min"] and r["ultimo_fim_local"] == "12:10:30"
    assert r["primeiro_inicio_local"] == "12:00:00" and r["atraso_inicio_segundos"] == 0
    assert r["duracao_falas_segundos"] == 30 and r["perguntas_nos_comentarios"] == 0
    assert r["chamadas_sem_pedido"] == 0 and r["vinhetas_distintas"] == 0
    assert r["maior_silencio_ms"] == {"voz": 900, "musica": None}
    assert r["silencios_acima_da_meta"] == {"voz": 1, "musica": None}
    assert r["passagens_por_tipo_de_final"] == {"fade": 1} and r["camas"] == ["Cama synthwave própria"]
    assert r["blocos_sem_faixa"] == []


def test_chamadas_sem_resposta_param_apos_duas_no_ar(db_session, account):
    from types import SimpleNamespace
    from app.live.roteiro import _chamadas_esgotadas
    from app.models.fila_ao_vivo import FilaAoVivo
    from zoneinfo import ZoneInfo

    programa = _programa(db_session, account)
    dia = datetime.datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()
    entrada = SimpleNamespace(db=db_session, programa=programa,
                              radialista=SimpleNamespace(timezone="America/Sao_Paulo"))
    for i in range(2):
        db_session.add(BlocoReproduzido(account_id=account.id, programa_id=programa.id,
            ocorrencia=f"{programa.id}:{dia}", token=str(i), tipo="chamada_ouvinte", fala="Manda seu pedido",
            estado="concluido", reproducao={"inicio_em": datetime.datetime.now(datetime.timezone.utc).isoformat()}))
    db_session.flush()
    assert _chamadas_esgotadas(entrada)
    db_session.add(FilaAoVivo(radio_config_id=programa.radio_config_id, programa_id=programa.id,
        estado="em_fila", texto_autorizado="Pedido aprovado", telefone="teste", tipo="musica",
        mensagem_usuario="Pedido aprovado"))
    db_session.flush()
    assert not _chamadas_esgotadas(entrada)


def test_conferencia_do_catalogo_aponta_o_que_falta(db_session):
    db_session.add(Musica(titulo="One", artista="U2", titulo_normalizado="one", artista_normalizado="u2",
                          youtube_video_id="v1", youtube_titulo="U2 - One (Live)", youtube_canal="U2VEVO"))
    db_session.commit()
    achados = conferir(db_session, [("U2", "One"), ("NSYNC", "I Want You Back"), ("*NSYNC", "I Want You Back")])
    assert achados["sem_duracao"] == ["U2 - One"] and achados["nao_e_estudio"]
    assert achados["obra_duplicada"] == ["*NSYNC - I Want You Back | NSYNC - I Want You Back"]
    assert len(achados["sem_video"]) == 2
