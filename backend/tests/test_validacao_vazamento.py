import pytest

from app.live import validacao_fala
from app.live.participacao import NomesParticipacao, mencoes_participacao


@pytest.mark.parametrize("frase", [
    "Eu não vou inventar qual gíria virou título de música.",
    "Seguindo as instruções, agora vem um clássico.",
    "Isso não está confirmado no roteiro.",
])
def test_instrucao_interna_sai_da_fala(frase):
    violacoes = validacao_fala.checar_vazamento(f"Boa tarde! {frase} Aumenta o som.", None)
    assert [v.regra for v in violacoes] == ["instrucao_interna"]
    assert validacao_fala.remover_frases(f"Boa tarde! {frase} Aumenta o som.", violacoes) == "Boa tarde! Aumenta o som."


def test_fala_comum_nao_e_vazamento():
    fala = "Quem inventou o passinho dos anos 80? Como eu ia dizendo, as instruções do videocassete eram um mistério."
    assert validacao_fala.checar_vazamento(fala, None) == []


@pytest.mark.parametrize("frase", [
    "Tem gente fazendo aniversário hoje em Guabiruba.",
    "Chegou um recado de aniversário.",
])
def test_aniversario_sem_registro_e_participacao_simulada(frase):
    assert [m.regra for m in mencoes_participacao(frase, NomesParticipacao())] == ["participacao_simulada"]


def test_convite_e_pedido_selecionado_continuam_liberados():
    assert mencoes_participacao("Faz aniversário hoje? Manda seu recado pra gente.", NomesParticipacao()) == []
    assert mencoes_participacao("Tem gente fazendo aniversário hoje.", NomesParticipacao(selecionados=("Cida",))) == []
