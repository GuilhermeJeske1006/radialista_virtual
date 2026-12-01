"""Migração única das escolhas de modelo para o plano único (app/db/migrations/plano_unico_20261201.py)."""
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config.settings import settings
from app.models.consumo_flex import ContaConsumo, TarifaIA

ANTES = {
    "1": {"texto": "claude-opus-5", "voz": "eleven_v4", "combinacao": "premium_v4", "programa_id": 1},
    "radialista:2": {"texto": "claude-haiku-4-5", "voz": "eleven_flash_v2_5", "combinacao": "essencial"},
    "4": {"texto": "claude-opus-5", "voz": "eleven_v3", "programa_id": 4},
    "whatsapp": {"texto": "claude-haiku-4-5", "voz": None, "programa_id": None},
}


def _banco(tarifas=("llm", "tts")):
    engine = create_engine("sqlite://")
    TarifaIA.__table__.create(engine)
    ContaConsumo.__table__.create(engine)
    with Session(engine) as db:
        if "llm" in tarifas:
            db.add(TarifaIA(id="t", tipo="llm", provedor="anthropic", modelo=settings.plano_modelo_texto, versao="1",
                            unidades={"entrada": {"preco": "2", "divisor": "1000000"},
                                      "saida": {"preco": "10", "divisor": "1000000"}}, cambio="5.5"))
        if "tts" in tarifas:
            db.add(TarifaIA(id="v", tipo="tts", provedor="elevenlabs", modelo=settings.plano_modelo_voz, versao="1",
                            unidades={"caracteres": {"preco": "0.10", "divisor": "1000"}}, cambio="5.5"))
        db.add(ContaConsumo(account_id=7, limite=0, exposicao=0, modelos=dict(ANTES)))
        db.commit()
    return engine


def _modelos(engine):
    with Session(engine) as db:
        return db.get(ContaConsumo, 7).modelos


def test_todas_as_escolhas_passam_para_o_plano_unico_uma_vez():
    from app.db.migrations.plano_unico_20261201 import aplicar

    engine = _banco()
    assert aplicar(engine) is True
    m = _modelos(engine)
    texto, voz = settings.plano_modelo_texto, settings.plano_modelo_voz
    assert m["1"] == {"texto": texto, "voz": voz, "combinacao": "locufy", "programa_id": 1}
    assert m["radialista:2"] == {"texto": texto, "voz": voz, "combinacao": "locufy"}
    assert m["4"]["voz"] == voz and m["4"]["combinacao"] == "locufy"
    # WhatsApp segue sem voz e sem combinação, só com o texto do plano.
    assert m["whatsapp"] == {"texto": texto, "voz": None, "programa_id": None}
    assert aplicar(engine) is False  # roda uma vez só


def test_sem_tarifa_dos_modelos_do_plano_nao_migra_nem_marca():
    from app.db.migrations.plano_unico_20261201 import aplicar

    engine = _banco(tarifas=("llm",))
    assert aplicar(engine) is False
    assert _modelos(engine) == ANTES
