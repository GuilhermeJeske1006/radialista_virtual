"""scripts/publicar_tarifas_producao.py: prévia não grava, aplicar libera o plano único e repetir não duplica."""
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.billing.combinacoes import catalogo
from app.models.consumo_flex import TarifaIA
from scripts import publicar_tarifas_producao as p


@pytest.fixture
def rodar(db_session, monkeypatch):
    monkeypatch.setattr("app.db.database.SessionLocal", sessionmaker(bind=db_session.get_bind()))

    def _rodar(*args):
        monkeypatch.setattr("sys.argv", ["publicar_tarifas_producao.py", *args])
        p.main()
    return _rodar


def test_previa_nao_grava(db_session, rodar, capsys):
    rodar()
    assert db_session.scalar(select(TarifaIA.id)) is None
    assert "publicaria: tts eleven_v4" in capsys.readouterr().out


def test_aplicar_libera_o_plano_unico_e_repetir_nao_duplica(db_session, rodar, capsys):
    assert catalogo(db_session)["combinacoes"] == []
    rodar("--aplicar")
    plano = catalogo(db_session)["combinacoes"]
    assert [c["id"] for c in plano] == ["locufy"] and plano[0]["preco_hora_brl"] > 0
    ids = set(db_session.scalars(select(TarifaIA.id)))
    modelos = {(t.tipo, t.modelo) for t in db_session.scalars(select(TarifaIA))}
    assert {("llm", "claude-sonnet-5-5"), ("llm", "claude-haiku-4-5"), ("tts", "eleven_v4"), ("stt", "scribe_v1")} <= modelos
    rodar("--aplicar")
    assert set(db_session.scalars(select(TarifaIA.id))) == ids
    assert "já publicada" in capsys.readouterr().out


def test_cache_de_leitura_do_sonnet_55_usa_o_coeficiente_de_0_05():
    from app.config.settings import settings
    unidades = p._llm(settings, "claude-sonnet-5-5")
    assert float(unidades["cache_read"]["preco"]) == pytest.approx(0.1) and float(unidades["cache_write"]["preco"]) == pytest.approx(2.5)
