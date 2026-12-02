import importlib.util
import pathlib

_spec = importlib.util.spec_from_file_location("custo_log", pathlib.Path(__file__).parents[1] / "scripts" / "custo_log.py")
custo_log = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(custo_log)

LOG = [
    "2026-11-27T14:55:10Z INFO:radialista.llm.custos:llm_consumo modelo=claude-opus-5 entrada=10000 saida=240 cache_write=0 cache_read=0 usd=0.056000",
    "2026-11-27T14:56:10Z INFO:radialista.llm.custos:llm_consumo modelo=claude-haiku-4-5 entrada=3700 saida=50 cache_write=0 cache_read=0 usd=0.004000",
    "2026-11-27T15:25:10Z INFO:radialista.tts:tts_consumo modelo=eleven_v4 caracteres=500 usd=0.050000",
    "linha sem consumo",
]


def test_le_llm_e_voz_e_soma_por_modelo():
    llm, tts, instantes = custo_log.ler(LOG)
    assert llm["claude-opus-5"]["usd"] == 0.056 and llm["claude-opus-5"]["entrada"] == 10000
    assert tts["eleven_v4"]["caracteres"] == 500 and len(instantes) == 3


def test_margem_bate_com_a_simulacao_do_plano():
    # Sem mensalidade: cliente paga só 2C; sobra = 0,9 × 2C − 1,15 C − 52 = 0,65 C − 52
    m = custo_log.margem(1.0, 100)  # C = 100
    assert round(m["receita"], 2) == 200.0
    assert round(m["sobra"], 2) == round(0.65 * 100 - 52, 2)


def test_saida_resume_custo_por_hora(capsys):
    assert custo_log.main(["--horas", "0.5"], entrada=LOG) == 0
    saida = capsys.readouterr().out
    assert "Custo por hora de programa: US$ 0.22" in saida and "margem" in saida


# --- Conciliação por edição (plano do Flashback, item 9) --------------------------------------------------

EDICAO = [
    "2026-12-02T15:00:00Z INFO:radialista.llm.custos:llm_consumo modelo=claude-sonnet-5-5 entrada=1000 saida=100 "
    "cache_write=0 cache_read=3000 usd=0.003300 conta=1 programa=3 funcionalidade=programa_ao_vivo operacao=a isenta=1 request_id=m1",
    "2026-12-02T15:00:05Z INFO:radialista.tts:tts_consumo modelo=eleven_v4 caracteres=1000 usd=0.080000 enviados=990 "
    "origem_unidades=cabecalho conta=1 programa=3 funcionalidade=locucao operacao=b isenta=1 request_id=r1",
    "2026-12-02T15:01:00Z WARNING:radialista.llm.custos:llm_pendente modelo=claude-sonnet-5-5 motivo=APITimeoutError "
    "conta=1 programa=3 funcionalidade=programa_ao_vivo operacao=c isenta=1",
    "2026-12-02T15:02:00Z INFO:radialista.llm.custos:llm_consumo modelo=claude-haiku-4-5 entrada=100 saida=10 "
    "cache_write=0 cache_read=0 usd=0.000200 conta=1 programa=- funcionalidade=tarefa operacao=d isenta=1 request_id=m2",
]


def test_edicao_isenta_mostra_custo_absorvido_pendentes_e_sem_atribuicao(capsys):
    assert custo_log.main(["--horas", "1", "--programa", "3"], entrada=EDICAO) == 0
    saida = capsys.readouterr().out
    assert "Custo do provedor: US$ 0.0833" in saida
    assert "Conta isenta: cobrança R$ 0,00" in saida
    # preço pagante usa a tarifa publicada da voz (0,10), não o custo do provedor (0,08)
    assert "R$ 1.14/h" in saida
    assert "llm claude-sonnet-5-5 APITimeoutError: 1" in saida
    assert "sem programa atribuído no período (fora do total): US$ 0.0002" in saida
    assert "origem das unidades: cabecalho 1" in saida and "8,35" not in saida
