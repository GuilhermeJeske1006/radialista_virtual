"""Plano do Flashback, item 6: duas horas com o relógio piloto, no simulador com dublês.

Cobre o que dá para medir sem áudio real: cadência de locução contra a configuração sem relógio, passagem das 14h,
voz mais lenta que a estimada (atraso) e faixas indisponíveis."""
import pytest

from scripts.simulacao.fixtures import DIR_FIXTURES, carregar_catalogo
from scripts.simular_hora import simular

CENARIO = DIR_FIXTURES / "cenarios" / "flashback_piloto.json"
RELOGIO = str(DIR_FIXTURES / "relogios_piloto" / "flashback_piloto.json")


def _rodar(**extra):
    campos = dict(formato="musical_curado", modelo_voz="eleven_v4", tts="duble", wpm_real=145,
                  relogio=RELOGIO, relogio_backend="fixture")
    campos.update(extra)
    return simular(CENARIO, **campos)


def _falas_por_hora(resultado):
    return len([e for e in resultado.as_run["eventos"] if e["tipo"] == "fala"]) / 2


def test_piloto_reduz_a_cadencia_e_fecha_as_14h():
    sem_relogio = _rodar(relogio_backend="nenhum")
    piloto = _rodar()

    assert _falas_por_hora(sem_relogio) >= 18          # a edição auditada: cerca de 23 blocos com texto por hora
    assert 7 <= _falas_por_hora(piloto) <= 11          # meta editorial de 8 a 10, mais o fechamento
    r = piloto.resumo
    assert r["hard_times_perdidos"] == 0 and r["encerramento_no_ar"] and r["estouro_fim_programa_s"] == 0
    assert r["pedido_indevido"] == 0 and r["ouvinte_inexistente"] == 0


@pytest.mark.parametrize("wpm_real", [120, 170])
def test_piloto_com_voz_fora_do_ritmo_estimado_nao_estoura(wpm_real):
    r = _rodar(wpm_real=wpm_real).resumo
    assert r["hard_times_perdidos"] == 0 and r["encerramento_no_ar"] and r["estouro_fim_programa_s"] == 0


def test_piloto_com_faixas_indisponiveis(monkeypatch):
    def com_falhas(identificador):
        catalogo = carregar_catalogo(identificador)
        faixas = [f.model_copy(update={"indisponivel": True}) if i % 5 == 0 else f
                  for i, f in enumerate(catalogo.faixas)]
        return catalogo.model_copy(update={"faixas": faixas})

    monkeypatch.setattr("scripts.simular_hora.carregar_catalogo", com_falhas)
    r = _rodar().resumo
    assert r["hard_times_perdidos"] == 0 and r["encerramento_no_ar"] and r["estouro_fim_programa_s"] == 0
