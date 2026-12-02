"""Combinações prontas de texto + voz para gerar e operar um locutor.

Uma combinação só é oferecida quando os modelos dela têm tarifa vigente publicada. O
preço por hora usa as premissas de docs/simulacao-plano-consumo.md sobre essas
tarifas: é referência para a escolha, não valor faturado (a fatura usa o medido).
"""
import json
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import func, select

from app.billing.flex import MICRO, calcular, conta_consumo, tarifa_atual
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
    recomendada: bool = False


# Limitação comum às combinações com Eleven v4 (docs/benchmarks/2026-10-08-eleven-v4).
LIMITACAO_V4 = "Voz lançada em setembro de 2026. Não aceita ajuste de velocidade da fala."
# Escuta às cegas de 23/11/2026 (docs/benchmarks/2026-11-23-entrega-voz): mesmas vozes, v4 nota 4,17 e v3 2,17.
LIMITACAO_V3 = "Na escuta às cegas, soou menos natural que a v4 com as mesmas vozes (entonação, pronúncia e ritmo)."

# Plano único (01/12/2026): o cliente não escolhe modelo. Um só locutor, equilibrado: texto do modelo definido em
# settings.plano_modelo_texto (instruções de rádio no prompt, ver app.live.formatos) e a voz Eleven v4, a mais natural
# na escuta às cegas. As combinações abaixo seguem definidas para ler escolhas antigas e para o script de
# comparação, mas só o plano único é oferecido (settings.ia_combinacoes).
PLANO_UNICO = "locufy"


def plano_unico() -> "Combinacao":
    return Combinacao(
        PLANO_UNICO, "Locufy", settings.plano_modelo_texto, settings.plano_modelo_voz,
        "Locução de rádio com pique, contexto e voz natural, com direção vocal (empolgação ou calma). "
        "Um só plano, ajustado para equilibrar qualidade e custo.",
        LIMITACAO_V4 if settings.plano_modelo_voz in ("eleven_v4", "eleven_v4_turbo") else "",
        recomendada=True,
    )


# Todas as combinações dos 3 modelos de texto com as 4 vozes (v4 tem
# a tarifa cheia da v3; a ordem oferecida vem de settings.ia_combinacoes, v4 antes da v3). Limitações
# vêm das avaliações em docs/benchmarks (2026-09-24-economia, 2026-09-25-combinacoes, 2026-10-08-eleven-v4
# e 2026-11-23-entrega-voz): sem prometer equivalência entre opções que executam a mesma tarefa.
COMBINACOES = (
    Combinacao(
        "premium", "Premium", "claude-opus-5", "eleven_v3",
        "Texto mais elaborado com a voz Eleven v3, com direção vocal (empolgação ou calma).",
        f"Maior custo. Falas muito longas demoram mais para ficar prontas. {LIMITACAO_V3}",
    ),
    Combinacao(
        "premium_v4", "Premium v4", "claude-opus-5", "eleven_v4",
        "Texto mais elaborado e a voz que soou mais natural na escuta às cegas, com direção vocal "
        "(empolgação ou calma) e pronta mais rápido que a v3. É a configuração padrão do Locufy.",
        f"Maior custo. {LIMITACAO_V4}",
        recomendada=True,
    ),
    Combinacao(
        "equilibrada", "Equilibrada", "claude-sonnet-5", "eleven_v3",
        "A voz Eleven v3 do Premium, com geração de texto mais barata.",
        f"Texto menos elaborado que o Premium em pautas com muitos detalhes. {LIMITACAO_V3}",
    ),
    Combinacao(
        "equilibrada_v4", "Equilibrada v4", "claude-sonnet-5", "eleven_v4",
        "A voz Eleven v4 com geração de texto mais barata.",
        f"Texto menos elaborado que o Premium em pautas com muitos detalhes. {LIMITACAO_V4}",
    ),
    Combinacao(
        "voz_premium", "Voz Premium", "claude-haiku-4-5", "eleven_v3",
        "Voz expressiva com o texto de menor custo.",
        "O texto chegou a acrescentar fato não informado nas avaliações. Revise falas sobre datas e eventos. "
        f"{LIMITACAO_V3}",
    ),
    Combinacao(
        "voz_premium_v4", "Voz Premium v4", "claude-haiku-4-5", "eleven_v4",
        "A voz Eleven v4 com o texto de menor custo.",
        "O texto chegou a acrescentar fato não informado nas avaliações. Revise falas sobre datas e eventos. "
        f"{LIMITACAO_V4}",
    ),
    Combinacao(
        "texto_premium", "Texto Premium", "claude-opus-5", "eleven_flash_v2_5",
        "O texto mais elaborado com a voz mais rápida e barata.",
        "Voz sem direção vocal e menos expressiva; pode trocar palavras por formas coloquiais (\"para\" → \"pra\").",
    ),
    Combinacao(
        "premium_v4_turbo", "Premium v4 Turbo", "claude-opus-5", "eleven_v4_turbo",
        "O texto do Premium com voz expressiva e direção vocal. Menor tempo de resposta nas avaliações.",
        LIMITACAO_V4,
    ),
    Combinacao(
        "agil", "Ágil", "claude-sonnet-5", "eleven_flash_v2_5",
        "Voz mais rápida e mais barata de gerar.",
        "Voz sem direção vocal e menos expressiva; pode trocar palavras por formas coloquiais (\"para\" → \"pra\").",
    ),
    Combinacao(
        "essencial", "Essencial", "claude-haiku-4-5", "eleven_flash_v2_5",
        "Menor custo por hora de programa.",
        "Nas avaliações, o texto acrescentou fato não informado e passou do tamanho pedido. Revise falas "
        "sobre datas e eventos. Voz sem direção vocal.",
    ),
    Combinacao(
        "equilibrada_v4_turbo", "Equilibrada v4 Turbo", "claude-sonnet-5", "eleven_v4_turbo",
        "Voz expressiva com direção vocal e geração de texto mais barata que o Premium.",
        f"Texto menos elaborado que o Premium em pautas com muitos detalhes. {LIMITACAO_V4}",
    ),
    Combinacao(
        "voz_premium_v4_turbo", "Voz Premium v4 Turbo", "claude-haiku-4-5", "eleven_v4_turbo",
        "Voz expressiva com direção vocal e o texto de menor custo.",
        "O texto chegou a acrescentar fato não informado nas avaliações. Revise falas sobre datas e eventos. "
        f"{LIMITACAO_V4}",
    ),
)

# O que cada modelo faz dentro do locutor, para o cliente entender a combinação. Mesmas
# fontes das limitações acima: nada além do que as avaliações mostraram.
MODELOS = {
    "claude-opus-5": {
        "funcao": "texto",
        "descricao": "O mais elaborado: aproveita melhor pautas com muitos detalhes e varia mais o jeito de falar.",
    },
    "claude-sonnet-5": {
        "funcao": "texto",
        "descricao": "Texto natural com custo menor. Em pautas com muitos detalhes, fica menos elaborado que o Opus.",
    },
    "claude-sonnet-5-5": {
        "funcao": "texto",
        "descricao": "Texto natural e conectado, com bom equilíbrio entre qualidade e custo.",
    },
    "claude-haiku-5-5": {
        "funcao": "texto",
        "descricao": "Texto rápido e de menor custo, guiado por instruções detalhadas de locução de rádio.",
    },
    "claude-haiku-4-5": {
        "funcao": "texto",
        "descricao": "O de menor custo. Nas avaliações, chegou a acrescentar fato não informado e a passar do "
                     "tamanho pedido.",
    },
    "eleven_v3": {
        "funcao": "voz",
        "descricao": "Expressiva, com direção vocal (empolgação ou calma). Falas muito longas demoram mais "
                     "para ficar prontas. Na escuta às cegas, soou menos natural que a v4 com as mesmas vozes.",
    },
    "eleven_v4": {
        "funcao": "voz",
        "descricao": "A mais natural na escuta às cegas, com direção vocal (empolgação ou calma). Nas "
                     "avaliações, ficou pronta mais rápido e com tempo mais estável que a v3. Não aceita "
                     "ajuste de velocidade da fala.",
    },
    "eleven_v4_turbo": {
        "funcao": "voz",
        "descricao": "Expressiva, com direção vocal (empolgação ou calma). Nas avaliações, "
                     "teve menor tempo de resposta que a v4. Não aceita ajuste de velocidade da fala.",
    },
    "eleven_flash_v2_5": {
        "funcao": "voz",
        "descricao": "A mais rápida e barata de gerar. Sem direção vocal, menos expressiva; pode trocar palavras "
                     "por formas coloquiais (\"para\" → \"pra\").",
    },
}

# Premissas de preço (01/12/2026), medidas em simulação de 1 h com LLM real (Sonnet 5.5, prompt completo de produção, sem
# cache de prompt: pior caso) em docs/analises/2026-12-01-custo-por-tipo-de-programa.md. O preço depende de quanta fala o
# tipo de programa tem: programa musical enxuto fala pouco, programa de conversa fala várias vezes mais. A estimativa
# antiga (1.500 tokens por geração) subestimava o prompt real em cerca de 6 vezes.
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
# Resposta de WhatsApp (01/12/2026, 10 mensagens reais de uma conversa, Sonnet 5.5 + Haiku 4.5, sem cache): cada mensagem
# passa por uma classificação (≈ 500 tokens de entrada, 70 de saída) e, quando a própria classificação não responde
# (pedido registrado, pergunta de esclarecimento), por uma resposta gerada (≈ 3.200 de entrada, 220 de saída). Preço de
# referência = pior caso: classificação + resposta gerada. Áudio e imagem do ouvinte (transcrição, visão) cobram à parte.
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

# Exemplos gerados por scripts/validar_combinacoes.py --exportar-exemplos: texto e áudio
# reais de cada combinação (mesmo pedido, mesma voz) e as unidades medidas na geração.
ARQUIVO_EXEMPLOS = Path(__file__).with_name("exemplos_combinacoes.json")


@lru_cache(maxsize=1)
def exemplos():
    try:
        return json.loads(ARQUIVO_EXEMPLOS.read_text())
    except (OSError, ValueError):
        return {}


def habilitadas():
    por_id = {c.id: c for c in (*COMBINACOES, plano_unico())}
    return [por_id[i] for i in settings.ia_combinacoes if i in por_id]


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


def _exemplo(c, tarifas):
    dados = exemplos().get(c.id)
    if not dados:
        return None
    # Preço do exemplo com a tarifa vigente: o mesmo cálculo que a fatura faria para essas unidades.
    preco = (calcular(tarifas["texto"], dados["unidades_texto"])[1]
             + calcular(tarifas["voz"], {"caracteres": dados["caracteres_voz"]})[1])
    return {"pedido": dados["pedido"], "texto": dados["texto"], "audio_url": dados["audio_url"],
            "duracao_segundos": dados["duracao_segundos"], "caracteres_voz": dados["caracteres_voz"],
            "voz_padrao": True, "preco_brl": _brl(preco)}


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
        "exemplo": _exemplo(c, tarifas),
        "tarifas": tarifas,
    }


def catalogo(db):
    """Combinações habilitadas cujos modelos (e o classificador auxiliar) têm tarifa vigente."""
    itens = []
    for c in habilitadas():
        try:
            tarifas = {"texto": tarifa_atual(db, "llm", c.texto), "voz": tarifa_atual(db, "tts", c.voz),
                       "classificacao": tarifa_atual(db, "llm", settings.llm_classification_model)}
        except HTTPException:
            continue
        itens.append(_publica(c, tarifas))
    # Só os modelos das combinações oferecidas, na ordem em que aparecem.
    usados = dict.fromkeys(m for item in itens for m in (item["modelo_texto"], item["modelo_voz"]))
    return {"combinacoes": itens, "modelos": {m: MODELOS[m] for m in usados if m in MODELOS},
            # Modelos usados quando o programa (ou o WhatsApp) não tem escolha gravada.
            "padrao": {"texto": settings.llm_model, "voz": settings.elevenlabs_model},
            "minutos_fala_por_hora": MINUTOS_FALA_POR_HORA,
            "horas_mes_referencia": HORAS_MES_REFERENCIA, "premissas": PREMISSAS}


def obter(db, combinacao_id):
    for item in catalogo(db)["combinacoes"]:
        if item["id"] == combinacao_id:
            return item
    raise HTTPException(422, "Combinação de modelos indisponível. Escolha outra opção.")


def aplicar_no_contexto(combinacao):
    """Gerações seguintes desta request (persona, programa, vinhetas) usam a combinação."""
    from app.billing.contexto_ia import atual
    conta = atual.get()
    if conta is not None and combinacao:
        conta.modelo_texto, conta.modelo_voz = combinacao["modelo_texto"], combinacao["modelo_voz"]


def salvar_escolha(db, account_id, combinacao, *, programa_id, radialista_id=None):
    """Grava a escolha do programa e, com radialista, o padrão para os próximos programas dele.
    Commita em seguida: manter o lock da conta abriria impasse com a medição da mesma request."""
    conta = conta_consumo(db, account_id)
    escolha = {"texto": combinacao["modelo_texto"], "voz": combinacao["modelo_voz"], "combinacao": combinacao["id"]}
    modelos = {**(conta.modelos or {}), str(programa_id): {**escolha, "programa_id": programa_id}}
    if radialista_id is not None:
        modelos[f"radialista:{radialista_id}"] = escolha
    conta.modelos = modelos
    db.commit()


def preco_operacao_brl(db, account_id, operacao):
    """Preço já medido desta operação (a geração que o cliente acabou de pedir)."""
    if not settings.ia_medicao_habilitada:
        return None
    total = db.scalar(select(func.coalesce(func.sum(UsoIA.preco), 0)).where(
        UsoIA.account_id == account_id, UsoIA.operacao == operacao, UsoIA.estado.in_(["medido", "concluido"])))
    return _brl(total or 0)
