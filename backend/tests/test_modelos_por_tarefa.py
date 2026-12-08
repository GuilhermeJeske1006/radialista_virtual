"""Parâmetros e tarifas dos modelos Anthropic padronizados (Sonnet 5.5 + Haiku 4.5)."""
from types import SimpleNamespace

import pytest

from app.config.settings import settings
from app.llm import client as llm
from app.llm import economia


@pytest.mark.parametrize("modelo,esperado", [
    ("claude-haiku-4-5", {}),
    ("claude-sonnet-5-5", {"thinking": {"type": "between_tools"}, "output_config": {"effort": "low"}}),
])
def test_parametros_por_modelo(modelo, esperado):
    assert llm.parametros_modelo(modelo, "low") == esperado


def test_tarifas_apenas_dos_modelos_padronizados():
    assert settings.ia_tarifas_llm == {
        "claude-sonnet-5-5": [2, 10],
        "claude-haiku-4-5": [1, 5],
    }
    assert settings.ia_coef_cache_leitura == {"claude-sonnet-5-5": 0.05}
    assert settings.ia_tarifas_tts == {"eleven_v4": 0.10}
    assert settings.ia_custo_tts == {"eleven_v4": 0.08}


def test_custo_da_leitura_de_cache_usa_o_coeficiente_do_modelo(monkeypatch, caplog):
    uso = dict(input_tokens=1000, output_tokens=100, cache_creation_input_tokens=0, cache_read_input_tokens=10_000)

    def responder(**kwargs):
        return SimpleNamespace(stop_reason="end_turn", id="r1", content=[SimpleNamespace(type="text", text="ok")],
                               usage=SimpleNamespace(**uso))

    monkeypatch.setattr(llm._client.messages, "create", responder)
    monkeypatch.setattr(economia, "reservar", lambda *a, **k: object())
    monkeypatch.setattr(economia, "concluir", lambda *a, **k: None)

    with caplog.at_level("INFO", logger="radialista.llm.custos"):
        assert llm.gerar_resposta("Regras", "Pedido") == "ok"
    sonnet55 = [r.getMessage() for r in caplog.records if "llm_consumo" in r.getMessage()][-1]
    # (2 × (1000 + 0,05 × 10000) + 10 × 100) / 1e6 = 0,004
    assert "usd=0.004000" in sonnet55

    with caplog.at_level("INFO", logger="radialista.llm.custos"):
        assert llm.gerar_classificacao("Classifique", "Pedido") == "ok"
    haiku45 = [r.getMessage() for r in caplog.records if "llm_consumo" in r.getMessage()][-1]
    # (1 × (1000 + 0,1 × 10000) + 5 × 100) / 1e6 = 0,0025
    assert "usd=0.002500" in haiku45
