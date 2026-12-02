import pytest

from app.numeros import normalizar_texto_fala, numero_por_extenso, substituir_valores_monetarios, valor_monetario_por_extenso


@pytest.mark.parametrize(
    "numero,esperado",
    [
        (0, "zero"),
        (7, "sete"),
        (15, "quinze"),
        (23, "vinte e três"),
        (30, "trinta"),
        (99, "noventa e nove"),
        (100, "cem"),
        (101, "cento e um"),
        (200, "duzentos"),
        (235, "duzentos e trinta e cinco"),
        (1000, "mil"),
        (1001, "mil e um"),
        (2024, "dois mil e vinte e quatro"),
        (1500, "mil e quinhentos"),
        (1988, "mil novecentos e oitenta e oito"),
        (-5, "menos cinco"),
        (-100, "menos cem"),
    ],
)
def test_numero_por_extenso(numero, esperado):
    assert numero_por_extenso(numero) == esperado


@pytest.mark.parametrize(
    "reais,centavos,esperado",
    [
        (19, 90, "dezenove reais e noventa centavos"),
        (1, 0, "um real"),
        (2, 0, "dois reais"),
        (0, 50, "cinquenta centavos"),
        (0, 1, "um centavo"),
        (0, 0, "zero reais"),
        (100, 0, "cem reais"),
    ],
)
def test_valor_monetario_por_extenso(reais, centavos, esperado):
    assert valor_monetario_por_extenso(reais, centavos) == esperado


def test_substituir_valores_monetarios_com_centavos():
    resultado = substituir_valores_monetarios("So hoje por R$ 19,90!")
    assert resultado == "So hoje por dezenove reais e noventa centavos!"


def test_substituir_valores_monetarios_sem_centavos():
    resultado = substituir_valores_monetarios("Custa R$ 100 na loja.")
    assert resultado == "Custa cem reais na loja."


def test_substituir_valores_monetarios_com_separador_de_milhar():
    resultado = substituir_valores_monetarios("Combo por R$ 1.499,90.")
    assert resultado == "Combo por mil quatrocentos e noventa e nove reais e noventa centavos."


def test_substituir_valores_monetarios_multiplas_ocorrencias():
    resultado = substituir_valores_monetarios("De R$ 39,90 por R$ 19,90.")
    assert resultado == "De trinta e nove reais e noventa centavos por dezenove reais e noventa centavos."


def test_substituir_valores_monetarios_sem_valor_nao_altera_texto():
    assert substituir_valores_monetarios("Sem preco nenhum aqui.") == "Sem preco nenhum aqui."


@pytest.mark.parametrize("texto,esperado", [
    ("R$ 1234,50", "mil duzentos e trinta e quatro reais e cinquenta centavos"),
    ("às 14:30", "às catorze horas e trinta"),
    ("às 02h00", "às duas horas"),
    ("87,5 FM", "oitenta e sete vírgula cinco efe eme"),
    ("WhatsApp (11) 99999-1234", "WhatsApp um um nove nove nove nove nove um dois três quatro"),
    ("20%", "vinte por cento"),
    ("25°C", "vinte e cinco graus Celsius"),
    ("01/01/2026", "primeiro de janeiro de dois mil e vinte e seis"),
    ("10/09/2026", "dez de setembro de dois mil e vinte e seis"),
])
def test_normalizacao_formatos_radio(texto, esperado):
    assert normalizar_texto_fala(texto) == esperado


def test_alias_nao_substitui_trechos_de_outras_palavras_nem_em_cascata():
    assert normalizar_texto_fala("AC/DC e Radiohead na Radio", {"AC/DC": "êi ci di ci", "Radio": "Rádio", "Rádio": "Outra"}) == "êi ci di ci e Radiohead na Rádio"


@pytest.mark.parametrize("texto,esperado", [
    ("Lançada em 1988.", "Lançada em mil novecentos e oitenta e oito."),
    ("Os anos 80 e 90.", "Os anos oitenta e noventa."),
    ("Faltam 2 horas.", "Faltam duas horas."),
    ("Agora 23ºC no centro.", "Agora vinte e três graus Celsius no centro."),
    ("Máxima de 22,5 °C.", "Máxima de vinte e dois vírgula cinco graus Celsius."),
    ("Guabiruba FM 98,3.", "Guabiruba FM noventa e oito vírgula três."),
    ("No ar o U2.", "No ar o U2."),
])
def test_anos_horas_temperatura_e_frequencia(texto, esperado):
    assert normalizar_texto_fala(texto) == esperado
