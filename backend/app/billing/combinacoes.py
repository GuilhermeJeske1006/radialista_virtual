"""Plano único de locução (Claude Sonnet 5.5 + ElevenLabs v4) e precificação de referência.

O catálogo só é oferecido quando os modelos do plano (texto, voz e classificador auxiliar) têm
tarifa vigente publicada. O preço por hora é referência por tipo de programa; a fatura usa o medido.
"""
from dataclasses import dataclass
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select

from app.billing.flex import MICRO, calcular, tarifa_atual
from app.config.settings import settings
from app.models.consumo_flex import UsoIA


@dataclass(frozen=True)
class Combinacao:
    id: str
    nome: str
    texto: str
    voz: str
    descricao: str
    limitacoes: str
    recomendada: bool = True


# Limitação do Eleven v4 (docs/benchmarks/2026-10-08-eleven-v4).
LIMITACAO_V4 = "Voz lançada em setembro de 2026. Não aceita ajuste de velocidade da fala."

PLANO_UNICO = "locufy"


def plano_unico() -> Combinacao:
    return Combinacao(
        PLANO_UNICO,
        "Locufy",
        settings.llm_model,
        settings.elevenlabs_model,
        "Locução de rádio com pique, contexto e voz natural, com direção vocal (empolgação ou calma). "
        "Um só plano, ajustado para equilibrar qualidade e custo.",
        LIMITACAO_V4,
        recomendada=True,
    )


MODELOS = {
    "claude-sonnet-5-5": {
        "funcao": "texto",
        "descricao": "Texto natural e conectado, com bom equilíbrio entre qualidade e custo.",
    },
    "eleven_v4": {
        "funcao": "voz",
        "descricao": "A mais natural na escuta às cegas, com direção vocal (empolgação ou calma). Não aceita "
                     "ajuste de velocidade da fala.",
    },
}


# Premissas de preço (01/12/2026), medidas em simulação de 1 h com LLM real (Sonnet 5.5, prompt completo de produção, sem
# cache de prompt: pior caso) em docs/analises/2026-12-01-custo-por-tipo-de-programa.md.
@dataclass(frozen=True)
class PerfilPrograma:
    id: str
    nome: str
    descricao: str
    minutos_fala: float      # minutos de fala nova por hora de programa
    geracoes: int            # chamadas ao modelo de texto por hora (inclui as reescritas)
    tokens_entrada: int      # média por chamada
    tokens_saida: int        # média por chamada
    caracteres: int          # caracteres de voz por hora


PERFIS = (
    PerfilPrograma("musical_enxuto", "Musical enxuto", "Pouca fala: o locutor só situa a música.",
                   1.7, 11, 7608, 109, 1316),
    PerfilPrograma("popular", "Popular e regional", "Recados, histórias curtas e vida local entre as músicas.",
                   4.7, 14, 7267, 186, 3524),
    PerfilPrograma("musical_curado", "Musical com locutor", "Música no centro, com links de rádio entre as faixas.",
                   6.5, 23, 9256, 117, 5087),
    PerfilPrograma("variedades", "Variedades e conversa", "Muita fala: serviço, assuntos do dia e quadros.",
                   18.8, 27, 8330, 324, 14501),
)
PERFIL_REFERENCIA = "musical_curado"
# Resposta de WhatsApp (01/12/2026, 10 mensagens reais de uma conversa, Sonnet 5.5 + Haiku 4.5, sem cache).
WHATSAPP_CLASSIFICACAO = (500, 70)
WHATSAPP_RESPOSTA = (3200, 220)
MINUTOS_FALA_POR_HORA = next(p.minutos_fala for p in PERFIS if p.id == PERFIL_REFERENCIA)
CLASSIFICACOES_POR_GERACAO = 3
TOKENS_ENTRADA_CLASSIFICACAO, TOKENS_SAIDA_CLASSIFICACAO = 500, 32
# Cenário mostrado quando ainda não há programa: 1 hora por dia, 30 dias.
HORAS_MES_REFERENCIA = 30

PREMISSAS = (
    "Estimativa para um programa musical com locutor (≈ 6 a 7 minutos de fala por hora); programas com mais conversa "
    "usam mais. Música e áudios já prontos não geram nova cobrança. O valor faturado segue as unidades realmente medidas."
)


def habilitadas() -> list[Combinacao]:
    return [plano_unico()]


def _brl(micro):
    return float((Decimal(micro) / MICRO).quantize(Decimal("0.0001")))


def _componentes_hora(tarifas, perfil=None):
    perfil = perfil or next(p for p in PERFIS if p.id == PERFIL_REFERENCIA)
    classificacoes = perfil.geracoes * CLASSIFICACOES_POR_GERACAO
    return {
        "texto": calcular(tarifas["texto"], {"entrada": perfil.tokens_entrada * perfil.geracoes,
                                             "saida": perfil.tokens_saida * perfil.geracoes})[1],
        "classificacao": calcular(tarifas["classificacao"], {"entrada": TOKENS_ENTRADA_CLASSIFICACAO * classificacoes,
                                                             "saida": TOKENS_SAIDA_CLASSIFICACAO * classificacoes})[1],
        "voz": calcular(tarifas["voz"], {"caracteres": perfil.caracteres})[1],
    }


def _publica(c, tarifas):
    componentes = _componentes_hora(tarifas)
    preco_hora = sum(componentes.values())
    por_perfil = [{"id": p.id, "nome": p.nome, "descricao": p.descricao, "minutos_fala_por_hora": p.minutos_fala,
                   "preco_hora_brl": _brl(sum(_componentes_hora(tarifas, p).values()))} for p in PERFIS]
    return {
        "id": c.id, "nome": c.nome, "descricao": c.descricao, "limitacoes": c.limitacoes,
        "recomendada": c.recomendada, "modelo_texto": c.texto, "modelo_voz": c.voz,
        "preco_hora_brl": _brl(preco_hora),
        "custo_hora_brl": {k: _brl(v) for k, v in componentes.items()},
        "preco_mes_referencia_brl": _brl(preco_hora * HORAS_MES_REFERENCIA),
        # Preço de 1.000 caracteres de locução (≈ 1 minuto de fala), com câmbio e acréscimo.
        "preco_mil_caracteres_brl": _brl(calcular(tarifas["voz"], {"caracteres": 1000})[1]),
        "por_perfil": por_perfil,
        "tarifas": tarifas,
    }


def catalogo(db):
    """Plano único quando os modelos padronizados (texto, voz e classificador) têm tarifa vigente."""
    c = plano_unico()
    itens = []
    try:
        tarifas = {
            "texto": tarifa_atual(db, "llm", c.texto),
            "voz": tarifa_atual(db, "tts", c.voz),
            "classificacao": tarifa_atual(db, "llm", settings.llm_classification_model),
        }
    except HTTPException:
        tarifas = None
    if tarifas is not None:
        itens.append(_publica(c, tarifas))
    usados = dict.fromkeys(m for item in itens for m in (item["modelo_texto"], item["modelo_voz"]))
    return {
        "combinacoes": itens,
        "modelos": {m: MODELOS[m] for m in usados if m in MODELOS},
        "padrao": {"texto": settings.llm_model, "voz": settings.elevenlabs_model},
        "minutos_fala_por_hora": MINUTOS_FALA_POR_HORA,
        "horas_mes_referencia": HORAS_MES_REFERENCIA,
        "premissas": PREMISSAS,
    }


def plano_ativo(db):
    """Devolve o plano único publicado ou None se as tarifas ainda não foram publicadas."""
    itens = catalogo(db)["combinacoes"]
    return itens[0] if itens else None


def preco_operacao_brl(db, account_id, operacao):
    """Preço já medido desta operação (a geração que o cliente acabou de pedir)."""
    if not settings.ia_medicao_habilitada:
        return None
    total = db.scalar(select(func.coalesce(func.sum(UsoIA.preco), 0)).where(
        UsoIA.account_id == account_id, UsoIA.operacao == operacao, UsoIA.estado.in_(["medido", "concluido"])))
    return _brl(total or 0)
