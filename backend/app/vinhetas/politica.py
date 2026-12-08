"""Taxonomia de vinhetagem e política declarativa por formato de programa.

Os valores numéricos seguem a skill `referencia-radio`: são hipóteses de projeto
declaradas em configuração, nunca constantes soltas na lógica de distribuição.
"""
from dataclasses import dataclass

from app.live.formatos import (
    ID_CURADO,
    ID_MUSICAL,
    ID_PADRAO,
    ID_POPULAR,
    ID_VARIEDADES,
    formato_do_programa,
)
from app.util.texto import sem_acento

PAPEIS_VINHETA: tuple[str, ...] = (
    "abertura",
    "passagem",
    "ida_intervalo",
    "volta_intervalo",
    "encerramento",
    "efeito",
)

# Papéis que entram na rotação automática do programa (efeitos sonoros ficam só no cartwall).
PAPEIS_POOL: tuple[str, ...] = (
    "abertura",
    "passagem",
    "ida_intervalo",
    "volta_intervalo",
    "encerramento",
)

# Papéis que podem virar slot simbólico ("vinheta:<papel>") em Programa.estrutura_blocos.
# Encerramento nunca entra no loop: toca uma única vez depois da fala de encerramento.
PAPEIS_SLOT_ESTRUTURA: tuple[str, ...] = (
    "abertura",
    "passagem",
    "ida_intervalo",
    "volta_intervalo",
)

SLOT_POR_PAPEL: dict[str, str] = {papel: f"vinheta:{papel}" for papel in PAPEIS_SLOT_ESTRUTURA}

ROTULO_PAPEL: dict[str, str] = {
    "abertura": "Abertura",
    "passagem": "Passagem",
    "ida_intervalo": "Ida de intervalo",
    "volta_intervalo": "Volta de intervalo",
    "encerramento": "Encerramento",
    "efeito": "Efeito sonoro",
}


@dataclass(frozen=True)
class PoliticaVinhetagem:
    """Regras de distribuição de vinhetas e comerciais por formato de programa."""

    # Invariante de rádio comercial: nunca mais de 1 vinheta por bloco editorial.
    max_vinhetas_por_bloco: int = 1
    # Quantidade mínima de blocos de conteúdo entre duas vinhetas de passagem.
    min_conteudo_entre_passagens: int = 2
    # Limite de slots de passagem numa mesma volta de estrutura_blocos.
    max_passagens_por_volta: int = 3
    # Quantos comerciais (spots) formam um break comercial antes de abrir um novo break.
    max_spots_por_break: int = 4
    # Quantos itens de conteúdo (música/fala) compõem um bloco editorial na segmentação.
    tamanho_bloco_conteudo: int = 3


POLITICA_PADRAO = PoliticaVinhetagem()

POLITICA_POR_FORMATO: dict[str, PoliticaVinhetagem] = {
    ID_PADRAO: PoliticaVinhetagem(
        max_vinhetas_por_bloco=1,
        min_conteudo_entre_passagens=2,
        max_passagens_por_volta=3,
        max_spots_por_break=4,
        tamanho_bloco_conteudo=3,
    ),
    # Pesquisa §4.4 (Alpha FM): preservar sequência musical contínua sem picotar a cada faixa.
    ID_MUSICAL: PoliticaVinhetagem(
        max_vinhetas_por_bloco=1,
        min_conteudo_entre_passagens=3,
        max_passagens_por_volta=2,
        max_spots_por_break=4,
        tamanho_bloco_conteudo=3,
    ),
    ID_CURADO: PoliticaVinhetagem(
        max_vinhetas_por_bloco=1,
        min_conteudo_entre_passagens=2,
        max_passagens_por_volta=3,
        max_spots_por_break=4,
        tamanho_bloco_conteudo=3,
    ),
    ID_POPULAR: PoliticaVinhetagem(
        max_vinhetas_por_bloco=1,
        min_conteudo_entre_passagens=2,
        max_passagens_por_volta=3,
        max_spots_por_break=4,
        tamanho_bloco_conteudo=3,
    ),
    ID_VARIEDADES: PoliticaVinhetagem(
        max_vinhetas_por_bloco=1,
        min_conteudo_entre_passagens=2,
        max_passagens_por_volta=3,
        max_spots_por_break=4,
        tamanho_bloco_conteudo=3,
    ),
}


def politica_do_programa(programa) -> PoliticaVinhetagem:
    formato = formato_do_programa(programa)
    return POLITICA_POR_FORMATO.get(formato.id, POLITICA_PADRAO)


def inferir_papel_por_categoria(nome_categoria: str | None) -> str:
    """Deduz o papel editorial padrão a partir do nome da categoria de vinhetagem."""
    if not nome_categoria or not nome_categoria.strip():
        return "passagem"
    normalizado = " ".join(sem_acento(nome_categoria.strip().lower()).split())
    if "efeito" in normalizado or "sfx" in normalizado or "cartwall" in normalizado:
        return "efeito"
    if "abertura" in normalizado or "vinhetao" in normalizado:
        return "abertura"
    if "encerramento" in normalizado or "fechamento" in normalizado or "despedida" in normalizado:
        return "encerramento"
    if (
        ("ida" in normalizado and ("intervalo" in normalizado or "break" in normalizado))
        or "entrada de intervalo" in normalizado
        or "entrada de break" in normalizado
        or "saida de bloco" in normalizado
    ):
        return "ida_intervalo"
    if (
        (("volta" in normalizado or "retorno" in normalizado) and ("intervalo" in normalizado or "break" in normalizado))
        or "saida de intervalo" in normalizado
        or "saida de break" in normalizado
    ):
        return "volta_intervalo"
    return "passagem"


def papel_efetivo(item, nome_categoria: str | None = None) -> str:
    """Retorna o papel editorial efetivo de uma vinheta (explícito ou inferido pela categoria)."""
    papel = getattr(item, "papel", None)
    if papel in PAPEIS_VINHETA:
        return papel
    return inferir_papel_por_categoria(nome_categoria)
