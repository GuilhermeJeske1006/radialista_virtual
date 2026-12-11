"""Plano do Flashback, item 6: duas horas com o relógio piloto, no simulador com dublês.

Cobre o que dá para medir sem áudio real: cadência de locução contra a configuração sem relógio, passagem das 14h,
voz mais lenta que a estimada (atraso) e faixas indisponíveis."""
import datetime
import json
import pathlib
from types import SimpleNamespace

import pytest

from app.live.formatos import formato_do_programa
from app.live.relogio import (CONFIG_PADRAO, Ocorrencia, Peca, PecasDisponiveis, RelogioHora, _Decisao,
                              montar_espelho)
from scripts.simulacao.fixtures import DIR_FIXTURES, carregar_catalogo
from scripts.simular_hora import simular

CENARIO = DIR_FIXTURES / "cenarios" / "flashback_piloto.json"
RELOGIO = str(DIR_FIXTURES / "relogios_piloto" / "flashback_piloto.json")
PILOTO = pathlib.Path(__file__).resolve().parents[1] / "app" / "live" / "relogios_piloto" / "flashback.json"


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
    assert r["hard_times_perdidos"] == 0 and r["encerramento_no_ar"]
    assert r["estouro_fim_programa_s"] <= CONFIG_PADRAO.tolerancia_hard_time_s
    assert r["pedido_indevido"] == 0 and r["ouvinte_inexistente"] == 0


@pytest.mark.parametrize("wpm_real", [120, 170])
def test_piloto_com_voz_fora_do_ritmo_estimado_nao_estoura(wpm_real):
    r = _rodar(wpm_real=wpm_real).resumo
    assert r["hard_times_perdidos"] == 0 and r["encerramento_no_ar"]
    # Passagem dentro da tolerância configurada; a ordem de sets varia por processo e muda frações de segundo.
    assert r["estouro_fim_programa_s"] <= CONFIG_PADRAO.tolerancia_hard_time_s


def test_piloto_com_faixas_indisponiveis(monkeypatch):
    def com_falhas(identificador):
        catalogo = carregar_catalogo(identificador)
        faixas = [f.model_copy(update={"indisponivel": True}) if i % 5 == 0 else f
                  for i, f in enumerate(catalogo.faixas)]
        return catalogo.model_copy(update={"faixas": faixas})

    monkeypatch.setattr("scripts.simular_hora.carregar_catalogo", com_falhas)
    r = _rodar().resumo
    assert r["hard_times_perdidos"] == 0 and r["encerramento_no_ar"]
    assert r["estouro_fim_programa_s"] <= CONFIG_PADRAO.tolerancia_hard_time_s


def test_identificacoes_do_piloto_alternam_as_vinhetas_de_passagem():
    """Pelo espelho, sem simulação: cada etapa de identificação pega a vinheta seguinte, em rodízio. A vinheta de
    reserva (quando nenhuma faixa cabe antes de um horário fixo) fica fora do rodízio."""
    inicio = datetime.datetime(2026, 12, 2, 15, tzinfo=datetime.timezone.utc)
    ocorrencia = Ocorrencia(inicio=inicio, fim=inicio + datetime.timedelta(hours=2), data=inicio.date())
    relogio = RelogioHora.model_validate(json.loads(PILOTO.read_text(encoding="utf-8"))["relogio"])
    pecas = PecasDisponiveis(vinhetas_passagem=(Peca(1, 8.0), Peca(2, 8.0), Peca(3, 8.0)))
    espelho = montar_espelho(relogio, ocorrencia, pecas=pecas)
    decisao = _Decisao(espelho, ocorrencia, inicio, formato_do_programa(SimpleNamespace(perfil_programacao="flashback")),
                       None, set(), pecas, CONFIG_PADRAO)

    escolhidas = [decisao._pecas_da_etapa(e)[0][2].id for e in espelho if e.tipo_efetivo == "identificacao"]

    assert len(escolhidas) >= 3
    primeira = (1, 2, 3).index(escolhidas[0])
    assert escolhidas == [(1, 2, 3)[(primeira + i) % 3] for i in range(len(escolhidas))]


def _passagens_da_edicao(data: datetime.date, pecas: PecasDisponiveis) -> list[int]:
    inicio = datetime.datetime(data.year, data.month, data.day, 15, tzinfo=datetime.timezone.utc)
    ocorrencia = Ocorrencia(inicio=inicio, fim=inicio + datetime.timedelta(hours=2), data=data)
    relogio = RelogioHora.model_validate(json.loads(PILOTO.read_text(encoding="utf-8"))["relogio"])
    espelho = montar_espelho(relogio, ocorrencia, pecas=pecas)
    decisao = _Decisao(espelho, ocorrencia, inicio, formato_do_programa(SimpleNamespace(perfil_programacao="flashback")),
                       None, set(), pecas, CONFIG_PADRAO)
    return [decisao._pecas_da_etapa(e)[0][2].id for e in espelho if e.tipo_efetivo == "identificacao"]


def test_rodizio_de_passagem_continua_de_uma_edicao_para_a_seguinte():
    """Com mais vinhetas no rodízio do que identificações numa edição, as edições seguintes continuam de onde a
    anterior parou: em poucas edições todas as vinhetas vão ao ar (antes só as primeiras tocavam, todo dia)."""
    pool = tuple(Peca(i, 8.0) for i in range(1, 11))
    pecas = PecasDisponiveis(vinhetas_passagem=pool)
    dia = datetime.date(2026, 12, 9)

    edicoes = [_passagens_da_edicao(dia + datetime.timedelta(days=d), pecas) for d in range(10)]
    por_edicao = len(edicoes[0])

    assert 0 < por_edicao < len(pool)
    assert edicoes[1][0] == pool[(pool.index(Peca(edicoes[0][-1], 8.0)) + 1) % len(pool)].id
    assert {v for edicao in edicoes for v in edicao} == {p.id for p in pool}
    # mesma edição, mesmo resultado (a chave de "já executada" leva o id da vinheta)
    assert _passagens_da_edicao(dia, pecas) == edicoes[0]


@pytest.mark.parametrize("tamanho", [3, 7, 10])
def test_rodizio_cobre_pool_em_duas_semanas_uteis_e_resiste_a_reinicio(tamanho):
    pecas = PecasDisponiveis(vinhetas_passagem=tuple(Peca(i, 8.0) for i in range(1, tamanho + 1)))
    inicio = datetime.date(2026, 11, 30)
    dias = [inicio + datetime.timedelta(days=d) for d in range(14)
            if (inicio + datetime.timedelta(days=d)).weekday() < 5]
    edicoes = {dia: _passagens_da_edicao(dia, pecas) for dia in dias}
    assert {v for edicao in edicoes.values() for v in edicao} == set(range(1, tamanho + 1))
    # Perder uma edição não muda a seleção das seguintes; reiniciar mantém a edição idempotente.
    assert _passagens_da_edicao(dias[7], pecas) == edicoes[dias[7]]
    assert _passagens_da_edicao(dias[0], pecas) == edicoes[dias[0]]
