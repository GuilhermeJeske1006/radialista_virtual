"""Regressões da edição de produção de 10/12/2026, sem chamadas pagas."""
import datetime as dt
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from freezegun import freeze_time

from app.live.formatos import formato_do_programa
from app.live.previa_relogio import previa
from app.live.relogio import CONFIG_PADRAO, Ocorrencia, Peca, PecasDisponiveis, RelogioHora, _Decisao, montar_espelho
from app.live.musical_curado import candidatos, avisos_editoriais
from app.live.separacao_artistas import artistas_recentes
from app.models.canal_whatsapp import BlocoReproduzido
from app.models.programa import Programa
from app.models.radio_config import RadioConfig

PILOTO = Path(__file__).resolve().parents[1] / "app/live/relogios_piloto/flashback.json"
DIA = dt.date(2026, 12, 10)
INICIO = dt.datetime(2026, 12, 10, 15, tzinfo=dt.timezone.utc)


def programa():
    return NS(id=3, perfil_programacao="flashback", horario_inicio=dt.time(12), horario_fim=dt.time(14),
              feriados_municipais=[], musicas_permitidas=[])


def relogio():
    return RelogioHora.model_validate(json.loads(PILOTO.read_text())["relogio"])


@pytest.mark.parametrize("duracao", [12, 20])
def test_abertura_tem_vinheta_e_apresentacao_dentro_dos_40_segundos(duracao):
    p, r = programa(), relogio()
    pecas = PecasDisponiveis(vinhetas_abertura=(Peca(31, duracao),))
    ocorrencia = Ocorrencia(INICIO, INICIO + dt.timedelta(hours=2), DIA)
    espelho = montar_espelho(r, ocorrencia, pecas=pecas)
    decisao = _Decisao(espelho, ocorrencia, INICIO, formato_do_programa(p), None, set(), pecas, CONFIG_PADRAO)
    vinheta = decisao._etapa_pecas(0)
    assert vinheta.tipo_bloco == "vinheta:31"
    decisao.executadas.add(vinheta.chave_estado)
    decisao.instante += dt.timedelta(seconds=duracao)
    fala = decisao._etapa_pecas(0)
    assert fala.tipo_bloco == "abertura"
    assert fala.orcamento_s[0] >= 20
    assert duracao + fala.orcamento_s[1] <= 40


def test_previa_comercial_usa_mesma_ordem_e_alerta_janela_curta():
    from app.live.relogio import PRESETS
    pecas = PecasDisponiveis(vinhetas_ida_intervalo=(Peca(1, 8),),
        patrocinadores=(Peca(2, 180), Peca(3, 180)), vinhetas_volta_intervalo=(Peca(4, 8),))
    resultado = previa(programa(), PRESETS["A"], DIA, "America/Sao_Paulo", pecas)
    janelas = [e for e in resultado["etapas"] if e["tipo_efetivo"] == "intervalo"]
    assert janelas
    for janela in janelas:
        assert [(p["tipo"], p["id"]) for p in janela["pecas"]] == [
            ("vinheta", 1), ("patrocinador", 2), ("patrocinador", 3), ("vinheta", 4)]
        assert janela["duracao_min_pecas_s"] == 376
    assert any("peças exigem 376 s" in aviso for aviso in resultado["avisos"])


def test_previa_explica_por_que_os_comerciais_nao_tocam():
    from app.live.relogio import PRESETS
    vazia = previa(programa(), PRESETS["A"], DIA, "America/Sao_Paulo", PecasDisponiveis())
    assert "Nenhum patrocinador ativo" in vazia["avisos"][0]
    assert all(e["tipo_efetivo"] == "musica" for e in vazia["etapas"] if e["tipo_configurado"] == "intervalo")
    sem_janela = previa(programa(), relogio(), DIA, "America/Sao_Paulo",
                        PecasDisponiveis(patrocinadores=(Peca(1, 30),)))
    assert any("não tem janela comercial" in a for a in sem_janela["avisos"])


def test_execucao_comercial_respeita_ordem_da_previa():
    from app.live.relogio import PRESETS
    pecas = PecasDisponiveis(vinhetas_ida_intervalo=(Peca(1, 8),),
        patrocinadores=(Peca(2, 30), Peca(3, 30)), vinhetas_volta_intervalo=(Peca(4, 8),))
    ocorrencia = Ocorrencia(INICIO, INICIO + dt.timedelta(hours=2), DIA)
    espelho = montar_espelho(PRESETS["A"], ocorrencia, pecas=pecas)
    indice = next(i for i, e in enumerate(espelho) if e.tipo_efetivo == "intervalo")
    decisao = _Decisao(espelho, ocorrencia, espelho[indice].inicio, formato_do_programa(programa()),
                      None, set(), pecas, CONFIG_PADRAO)
    for tipo, duracao in [("vinheta:1", 8), ("patrocinador:2", 30), ("patrocinador:3", 30), ("vinheta:4", 8)]:
        plano = decisao._etapa_intervalo(indice)
        assert plano.tipo_bloco == tipo
        decisao.executadas.add(plano.chave_estado)
        decisao.instante += dt.timedelta(seconds=duracao)
    assert decisao._etapa_intervalo(indice) is None


def test_flashback_rejeita_2001_e_obra_sem_metadados():
    p = programa()
    p.musicas_permitidas = ["Titãs - Epitáfio", "Artista inexistente - Obra desconhecida", "Cher - Believe"]
    assert candidatos(p, set(), set()) == [("Cher", "Believe")]


@freeze_time(INICIO)
def test_separacao_usa_inicio_real_e_fila_em_vez_da_hora_de_geracao(db_session, account):
    radio = RadioConfig(account_id=account.id)
    db_session.add(radio)
    db_session.flush()
    p = Programa(radio_config_id=radio.id, nome="Flashback", horario_inicio=dt.time(12), horario_fim=dt.time(14))
    db_session.add(p)
    db_session.flush()
    for i, (artista, inicio, previsto, estado) in enumerate([
        ("Men at Work", 42, None, "concluido"), ("Toto", 45, None, "concluido"),
        ("Queen", None, 5, "preparado"), ("Cher", None, 0, "cancelado"),
    ]):
        reproducao = {"inicio_em": (INICIO - dt.timedelta(minutes=inicio)).isoformat()} if inicio is not None else {
            "inicio_previsto": (INICIO + dt.timedelta(minutes=previsto)).isoformat()}
        faixa = {"video_id": str(i), "titulo": "Obra", "canal": artista}
        db_session.add(BlocoReproduzido(account_id=account.id, programa_id=p.id, token=str(i),
            ocorrencia=f"{p.id}:{DIA}", tipo="musica", fala="", estado=estado,
            criado_em=INICIO - dt.timedelta(minutes=55), reproducao=reproducao,
            musica={"planejadas": [faixa], "executadas": [faixa] if estado == "concluido" else []}))
    db_session.flush()
    assert artistas_recentes(db_session, p.id, INICIO) == {"menatwork", "queen"}


def test_revisao_editorial_detecta_formula_sem_rejeitar_anuncio_variado():
    historico = ("Esse refrão marcou.", "A guitarra chega forte.", "O baixo muda o clima.", "Uma pausa no dia.")
    assert any("25%" in a for a in avisos_editoriais("[calm] Essa música dá energia.", historico))
    assert not avisos_editoriais("O piano muda a cor da seleção.", historico)


def test_custos_isentos_e_incompletos_nao_inventam_margem():
    from app.billing.relatorio_edicao import resumir
    tarifa = {"unidades": {"caracteres": {"preco": 1, "divisor": 1}}, "cambio": 1, "acrescimo": 100}
    uso = NS(id="voz", operacao="a", custo_bruto=1_000_000, reserva_interna=150_000,
             preco=0, tarifa=tarifa, unidades={"caracteres": 1},
             contexto={"isenta": True, "custo_provedor_micro": 800_000, "conciliacao": "estimado"})
    resumo = resumir([uso])
    assert resumo["receita"] == 0
    assert resumo["preco_simulado_tarifa"] == 2_000_000
    assert resumo["custo_absorvido_isencao"] == 800_000
    assert resumo["margem_bruta_estimada"] is None
    uso.preco = 2_000_000
    resumo = resumir([uso])
    assert resumo["margem_bruta_estimada"] == pytest.approx(.6)
    assert resumo["margem_apos_reserva_estimada"] == pytest.approx(.525)
    uso.contexto = {"conciliacao": "pendente"}
    resumo = resumir([uso])
    assert resumo["chamadas_pendentes_conciliacao"] == ["voz"]
    assert resumo["custo_provedor_estimado_total"] is None
    assert resumo["margem_bruta_estimada"] is None


def test_atribuicao_do_worker_nao_vaza_para_outros_programas():
    from app.billing.contexto_ia import ContaIA, atual, atribuicao_preparacao
    conta = ContaIA(programa_id=1, ocorrencia="1:2026-12-10", fase="ao_vivo")
    token = atual.set(conta)
    try:
        with pytest.raises(RuntimeError), atribuicao_preparacao(NS(id=2)):
            assert atual.get().programa_id == 2
            assert atual.get().ocorrencia is None
            assert atual.get().fase == "preparacao_compartilhada"
            raise RuntimeError("falha simulada")
        assert atual.get() is conta
        assert conta.ocorrencia == "1:2026-12-10"
    finally:
        atual.reset(token)
