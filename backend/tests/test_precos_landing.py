"""Os preços da landing são gerados do mesmo cálculo do painel e não podem ficar para trás (scripts/gerar_precos_landing.py)."""
import re
import sys

import pytest

from scripts import gerar_precos_landing as g


def test_landing_esta_em_dia_com_o_calculo_de_preco(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["gerar_precos_landing.py", "--conferir"])
    g.main()  # sai com código 1 e lista o arquivo se config.js ou index.html estiverem desatualizados


def test_preco_cresce_com_a_fala_do_tipo_de_programa():
    por_hora = {p["id"]: p["por_hora"] for p in g.precos()["perfis"]}
    assert por_hora["musical_enxuto"] < por_hora["popular"] < por_hora["musical_curado"] < por_hora["variedades"]


def test_texto_do_site_cita_faixa_real_e_nao_a_promessa_antiga():
    html = (g.RAIZ / "index.html").read_text()
    for antigo in ("8,35", "3,86", "7,46", "Premium v4", "6 minutos de fala"):
        assert antigo not in html
    precos = g.precos()["perfis"]
    menor, maior = g.moeda(min(p["por_hora"] for p in precos)), g.moeda(max(p["por_hora"] for p in precos))
    assert re.search(rf"a partir de ≈&nbsp;<!--preco:min-->{re.escape(menor)}<!--/preco:min-->", html)
    assert menor in html and maior in html


def test_conferir_acusa_arquivo_desatualizado(monkeypatch, tmp_path):
    (tmp_path / "config.js").write_text("antigo")
    (tmp_path / "index.html").write_text((g.RAIZ / "index.html").read_text())
    monkeypatch.setattr(g, "RAIZ", tmp_path)
    monkeypatch.setattr(sys, "argv", ["gerar_precos_landing.py", "--conferir"])
    with pytest.raises(SystemExit) as saida:
        g.main()
    assert saida.value.code == 1
