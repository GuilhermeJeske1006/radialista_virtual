"""Onde as vinhetas e comerciais entram em Programa.estrutura_blocos e no pool de rotação.

A estrutura roda em loop no ao vivo (ver _tipo_proximo_bloco em app.live.router), então a
vizinhança de um bloco é cíclica: o primeiro item encosta no último.

No modo ``por_blocos`` (padrão rádio comercial):
- Cada vinheta é classificada pelo papel editorial (abertura, passagem, ida_intervalo,
  volta_intervalo, encerramento, efeito).
- Efeitos sonoros nunca entram na grade automática (ficam apenas no cartwall do Ao Vivo).
- Encerramento nunca entra em ``estrutura_blocos`` (toca uma vez no fim, via pool).
- Vinhetas elegíveis entram no pool de rotação do programa (``programa_vinhetas``) e a
  grade recebe slots simbólicos (``vinheta:abertura``, ``vinheta:passagem``,
  ``vinheta:ida_intervalo``, ``vinheta:volta_intervalo``) respeitando no máximo 1 vinheta
  por bloco editorial.
- Comerciais (``patrocinador:<id>``) são agrupados em breaks comerciais entre blocos.
- Em programas com ``relogio_hora``, vinhetas alimentam a rotação do relógio sem poluir
  ``estrutura_blocos``.
"""
from dataclasses import dataclass, field
import re
from typing import Literal

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.live.formatos import formato_do_programa
from app.models.biblioteca_audio import BibliotecaAudioItem
from app.models.categoria_vinheta import CategoriaVinheta
from app.models.programa import Programa
from app.models.programa_vinheta import ProgramaVinheta
from app.models.radio_config import RadioConfig
from app.util.texto import sem_acento
from app.vinhetas.politica import (
    PAPEIS_POOL,
    SLOT_POR_PAPEL,
    PoliticaVinhetagem,
    papel_efetivo,
    politica_do_programa,
)

_INSERCAO_RE = re.compile(r"^(vinheta:(?:\d+|abertura|passagem|ida_intervalo|volta_intervalo)|patrocinador:\d+)$")
_VINHETA_ID_RE = re.compile(r"^vinheta:(\d+)$")
_VINHETA_SLOT_RE = re.compile(r"^vinheta:(abertura|passagem|ida_intervalo|volta_intervalo)$")
_PATROCINADOR_RE = re.compile(r"^patrocinador:(\d+)$")

_PREFIXOS_NOTICIA = ("noticia", "escalada", "servico", "plantao", "reporter", "giro", "manchete", "boletim", "jornal")

ModoInsercao = Literal["por_blocos", "intercalar", "fim", "inicio"]


def bloco_vinheta(vinheta_id: int) -> str:
    return f"vinheta:{vinheta_id}"


def bloco_slot_vinheta(papel: str) -> str:
    return SLOT_POR_PAPEL[papel]


def eh_vinheta(bloco: str) -> bool:
    limpo = bloco.strip()
    return bool(_VINHETA_ID_RE.match(limpo) or _VINHETA_SLOT_RE.match(limpo))


def eh_slot_vinheta(bloco: str) -> str | None:
    match = _VINHETA_SLOT_RE.match(bloco.strip())
    return match.group(1) if match else None


def id_vinheta_do_bloco(bloco: str) -> int | None:
    match = _VINHETA_ID_RE.match(bloco.strip())
    return int(match.group(1)) if match else None


def eh_patrocinador(bloco: str) -> bool:
    return bool(_PATROCINADOR_RE.match(bloco.strip()))


def _eh_insercao(bloco: str) -> bool:
    return bool(_INSERCAO_RE.match(bloco.strip()))


def _eh_musica(bloco: str) -> bool:
    normalizado = sem_acento(bloco.strip().lower())
    return normalizado == "musica" or normalizado.startswith(("musica ", "musica_"))


def _eh_noticia(bloco: str) -> bool:
    normalizado = sem_acento(bloco.strip().lower())
    return any(
        normalizado == prefixo or normalizado.startswith((f"{prefixo} ", f"{prefixo}_"))
        for prefixo in _PREFIXOS_NOTICIA
    )


def _eh_fala_abertura(bloco: str) -> bool:
    return sem_acento(bloco.strip().lower()) == "abertura"


def _papel_do_bloco_vinheta(bloco: str, papeis_por_id: dict[int, str]) -> str | None:
    slot = eh_slot_vinheta(bloco)
    if slot is not None:
        return slot
    vid = id_vinheta_do_bloco(bloco)
    if vid is not None:
        return papeis_por_id.get(vid, "passagem")
    return None


def _cabe_em(estrutura: list[str], indice: int) -> bool:
    """Inserir em `indice` (empurrando o item atual pra frente) nao cola a vinheta em outra
    vinheta/patrocinador -- nem do lado de tras (item anterior, ciclico) nem da frente."""
    if not estrutura:
        return True
    anterior = estrutura[indice - 1] if indice > 0 else estrutura[-1]
    seguinte = estrutura[indice] if indice < len(estrutura) else estrutura[0]
    return not _eh_insercao(anterior) and not _eh_insercao(seguinte)


def _primeira_posicao_valida(estrutura: list[str], preferidas: list[int]) -> int | None:
    vistas = set()
    for indice in preferidas + list(range(len(estrutura) + 1)):
        if indice in vistas or not 0 <= indice <= len(estrutura):
            continue
        vistas.add(indice)
        if _cabe_em(estrutura, indice):
            return indice
    return None


def _posicao_passagem(estrutura: list[str]) -> int:
    """Logo antes do segundo bloco de musica; com menos de duas musicas, no meio da lista."""
    musicas = [i for i, bloco in enumerate(estrutura) if _eh_musica(bloco)]
    if len(musicas) >= 2:
        return musicas[1]
    return len(estrutura) // 2


def roteiro_base(programa: Programa) -> list[str]:
    """Roteiro que o ao vivo usaria com a estrutura vazia -- materializado antes de inserir as
    vinhetas, senao a estrutura ficaria so' com vinhetas e o programa perderia o roteiro padrao (o do formato do
    programa, app.live.formatos)."""
    return list(formato_do_programa(programa).roteiro_padrao)


def inserir_vinhetas_na_estrutura(programa: Programa, vinhetas: list[BibliotecaAudioItem]) -> list[str]:
    """Abertura no índice 0 e passagem no meio; o seletor limita cada uma ao seu momento.

    A estrutura roda em ciclo, mas ``app.live.roteiro.vinheta_permitida_no_momento``
    impede a abertura de reaparecer nas voltas seguintes. Encerramento NUNCA entra: o
    ao vivo toca essa vinheta apenas depois da fala de encerramento.
    """
    estrutura = [b for b in (programa.estrutura_blocos or []) if b.strip()] or roteiro_base(programa)
    por_papel = {v.papel: v for v in vinhetas if v.id is not None}

    abertura = por_papel.get("abertura")
    if (
        abertura is not None
        and bloco_vinheta(abertura.id) not in estrutura
        and SLOT_POR_PAPEL["abertura"] not in estrutura
    ):
        indice = _primeira_posicao_valida(estrutura, [0])
        if indice is not None:
            estrutura.insert(indice, bloco_vinheta(abertura.id))

    passagem = por_papel.get("passagem")
    if (
        passagem is not None
        and bloco_vinheta(passagem.id) not in estrutura
        and SLOT_POR_PAPEL["passagem"] not in estrutura
    ):
        alvo = _posicao_passagem(estrutura)
        indice = _primeira_posicao_valida(estrutura, [alvo, alvo + 1, alvo - 1])
        if indice is not None:
            estrutura.insert(indice, bloco_vinheta(passagem.id))

    programa.estrutura_blocos = estrutura
    flag_modified(programa, "estrutura_blocos")
    return estrutura


def inserir_blocos_na_estrutura(
    programa: Programa,
    blocos: list[str],
    modo: ModoInsercao = "intercalar",
    evitar_duplicados: bool = True,
) -> tuple[list[str], list[str], list[str]]:
    """Insere blocos de vinheta/patrocinador na estrutura existente do programa (modos legados).

    Devolve (estrutura_final, adicionados, ignorados). Quando o programa ainda nao tem
    estrutura personalizada, materializa o roteiro padrao do formato antes de inserir para
    nao perder os blocos de musica/fala.
    """
    estrutura = [b for b in (programa.estrutura_blocos or []) if b.strip()] or roteiro_base(programa)

    existentes = set(estrutura)
    a_adicionar: list[str] = []
    ignorados: list[str] = []
    for bloco in blocos:
        limpo = bloco.strip()
        if not limpo:
            continue
        if evitar_duplicados and (limpo in existentes or limpo in a_adicionar):
            ignorados.append(limpo)
            continue
        a_adicionar.append(limpo)

    if not a_adicionar:
        return estrutura, [], ignorados

    if modo == "fim":
        estrutura.extend(a_adicionar)
    elif modo == "inicio":
        estrutura = [*a_adicionar, *estrutura]
    else:
        for posicao_relativa, bloco in enumerate(a_adicionar):
            # Alvo proporcional ao longo do roteiro, evitando empurrar antes da abertura no indice 0.
            alvo = round(((posicao_relativa + 1) * len(estrutura)) / (len(a_adicionar) + 1))
            alvo = max(1, min(alvo, len(estrutura)))
            candidatos = sorted(range(1, len(estrutura) + 1), key=lambda idx: (abs(idx - alvo), idx))
            indice = next((idx for idx in candidatos if _cabe_em(estrutura, idx)), alvo)
            estrutura.insert(indice, bloco)

    programa.estrutura_blocos = estrutura
    flag_modified(programa, "estrutura_blocos")
    return estrutura, a_adicionar, ignorados


# ------------------------------------------------------------------------------------------------
# Planejamento por blocos (padrão rádio comercial)
# ------------------------------------------------------------------------------------------------

@dataclass
class SegmentoEstrutura:
    tipo: Literal["abertura", "bloco", "break"]
    rotulo: str
    itens: list[str]
    vinhetas_count: int = 0


@dataclass
class PlanoInsercaoPrograma:
    programa_id: int
    nome: str
    usa_relogio: bool
    estrutura_blocos: list[str]
    adicionados: list[str] = field(default_factory=list)
    ignorados: list[str] = field(default_factory=list)
    pool_adicionados: dict[str, list[int]] = field(default_factory=dict)
    pool_promovidos: dict[str, list[int]] = field(default_factory=dict)
    pool_totais: dict[str, int] = field(default_factory=dict)
    blocos_resumo: list[SegmentoEstrutura] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)


def segmentar_estrutura(
    estrutura: list[str],
    politica: PoliticaVinhetagem,
    papeis_por_id: dict[int, str] | None = None,
) -> list[SegmentoEstrutura]:
    """Divide uma ``estrutura_blocos`` em segmentos de rádio (abertura, blocos de conteúdo e breaks)."""
    papeis = papeis_por_id or {}
    segmentos: list[SegmentoEstrutura] = []
    i = 0
    n = len(estrutura)

    # 1. Abertura inicial (vinheta de abertura e/ou fala "abertura" no começo da lista).
    abertura_itens: list[str] = []
    if i < n and _papel_do_bloco_vinheta(estrutura[i], papeis) == "abertura":
        abertura_itens.append(estrutura[i])
        i += 1
    if i < n and _eh_fala_abertura(estrutura[i]):
        abertura_itens.append(estrutura[i])
        i += 1
    if abertura_itens:
        segmentos.append(
            SegmentoEstrutura(
                tipo="abertura",
                rotulo="Abertura",
                itens=abertura_itens,
                vinhetas_count=sum(1 for x in abertura_itens if eh_vinheta(x)),
            )
        )

    bloco_idx = 0
    break_idx = 0
    atual_itens: list[str] = []
    atual_conteudo = 0

    def _fechar_bloco():
        nonlocal bloco_idx, atual_itens, atual_conteudo
        if not atual_itens:
            return
        bloco_idx += 1
        segmentos.append(
            SegmentoEstrutura(
                tipo="bloco",
                rotulo=f"Bloco {bloco_idx}",
                itens=list(atual_itens),
                vinhetas_count=sum(1 for x in atual_itens if eh_vinheta(x)),
            )
        )
        atual_itens = []
        atual_conteudo = 0

    while i < n:
        item = estrutura[i]
        # Detecta início de break comercial: [vinheta:ida_intervalo] + patrocinador:+ + [vinheta:volta_intervalo].
        eh_inicio_break = eh_patrocinador(item) or (
            _papel_do_bloco_vinheta(item, papeis) == "ida_intervalo"
            and i + 1 < n
            and eh_patrocinador(estrutura[i + 1])
        )
        if eh_inicio_break:
            _fechar_bloco()
            break_itens: list[str] = []
            if _papel_do_bloco_vinheta(estrutura[i], papeis) == "ida_intervalo":
                break_itens.append(estrutura[i])
                i += 1
            while i < n and eh_patrocinador(estrutura[i]):
                break_itens.append(estrutura[i])
                i += 1
            if i < n and _papel_do_bloco_vinheta(estrutura[i], papeis) == "volta_intervalo":
                break_itens.append(estrutura[i])
                i += 1
            break_idx += 1
            segmentos.append(
                SegmentoEstrutura(
                    tipo="break",
                    rotulo=f"Intervalo {break_idx}",
                    itens=break_itens,
                    vinhetas_count=sum(1 for x in break_itens if eh_vinheta(x)),
                )
            )
            continue

        if eh_vinheta(item):
            # Se o bloco atual já tem conteúdo suficiente e já tem vinheta, fecha antes de abrir novo bloco.
            if atual_conteudo >= politica.tamanho_bloco_conteudo and any(eh_vinheta(x) for x in atual_itens):
                _fechar_bloco()
            atual_itens.append(item)
            i += 1
            continue

        # Item de conteúdo (música, fala, notícia, quadro...).
        if atual_conteudo >= politica.tamanho_bloco_conteudo:
            _fechar_bloco()
        atual_itens.append(item)
        atual_conteudo += 1
        i += 1

    _fechar_bloco()
    return segmentos


def _coletar_pool_existente(
    db: Session, account_id: int, programa: Programa
) -> tuple[dict[str, list[int]], dict[int, str], dict[int, str]]:
    """Devolve (pool_por_papel, papeis_por_id, usos_por_id) considerando ProgramaVinheta + auto do programa."""
    categorias = {
        c.id: c.nome
        for c in db.query(CategoriaVinheta).filter_by(account_id=account_id, tipo="biblioteca").all()
    }
    pool: dict[str, list[int]] = {p: [] for p in PAPEIS_POOL}
    papeis_por_id: dict[int, str] = {}
    usos_por_id: dict[int, str] = {}

    vinculos = (
        db.query(ProgramaVinheta, BibliotecaAudioItem)
        .join(BibliotecaAudioItem, ProgramaVinheta.biblioteca_audio_id == BibliotecaAudioItem.id)
        .filter(
            ProgramaVinheta.programa_id == programa.id,
            BibliotecaAudioItem.account_id == account_id,
            BibliotecaAudioItem.ativo.is_(True),
        )
        .order_by(ProgramaVinheta.ordem.asc(), ProgramaVinheta.id.asc())
        .all()
    )
    for vinculo, item in vinculos:
        if vinculo.papel in pool and item.id not in pool[vinculo.papel]:
            pool[vinculo.papel].append(item.id)
        papeis_por_id[item.id] = vinculo.papel
        usos_por_id[item.id] = getattr(item, "uso", "generica") or "generica"

    autos = (
        db.query(BibliotecaAudioItem)
        .filter_by(account_id=account_id, programa_id=programa.id, origem="auto", ativo=True)
        .order_by(BibliotecaAudioItem.id.asc())
        .all()
    )
    for item in autos:
        papel = papel_efetivo(item, categorias.get(item.categoria_id))
        if papel in pool and item.id not in pool[papel]:
            pool[papel].append(item.id)
        papeis_por_id.setdefault(item.id, papel)
        usos_por_id.setdefault(item.id, getattr(item, "uso", "generica") or "generica")

    # Também carrega metadados de vinhetas fixas já presentes na estrutura_blocos.
    ids_estrutura = [
        vid for b in (programa.estrutura_blocos or []) if (vid := id_vinheta_do_bloco(b)) is not None
    ]
    faltantes = [vid for vid in ids_estrutura if vid not in papeis_por_id]
    if faltantes:
        for item in (
            db.query(BibliotecaAudioItem)
            .filter(BibliotecaAudioItem.account_id == account_id, BibliotecaAudioItem.id.in_(faltantes))
            .all()
        ):
            papel = papel_efetivo(item, categorias.get(item.categoria_id))
            papeis_por_id[item.id] = papel
            usos_por_id[item.id] = getattr(item, "uso", "generica") or "generica"

    return pool, papeis_por_id, usos_por_id


def _inserir_comerciais_em_breaks(
    estrutura: list[str],
    spots_novos: list[str],
    politica: PoliticaVinhetagem,
    papeis_por_id: dict[int, str],
) -> tuple[list[str], list[str]]:
    """Agrupa patrocinadores em breaks comerciais entre blocos (até max_spots_por_break por break)."""
    if not spots_novos:
        return estrutura, []

    resultado = list(estrutura)
    adicionados: list[str] = []
    restantes = list(spots_novos)

    # 1. Preenche breaks comerciais já existentes que tenham vaga abaixo de max_spots_por_break.
    i = 0
    while i < len(resultado) and restantes:
        if eh_patrocinador(resultado[i]):
            inicio = i
            while i < len(resultado) and eh_patrocinador(resultado[i]):
                i += 1
            tamanho_atual = i - inicio
            vagas = max(0, politica.max_spots_por_break - tamanho_atual)
            if vagas > 0:
                lote = restantes[:vagas]
                restantes = restantes[vagas:]
                for offset, spot in enumerate(lote):
                    resultado.insert(i + offset, spot)
                    adicionados.append(spot)
                i += len(lote)
            continue
        i += 1

    # 2. Spots restantes formam novos breaks comerciais entre blocos editoriais.
    while restantes:
        lote = restantes[: politica.max_spots_por_break]
        restantes = restantes[politica.max_spots_por_break :]
        segmentos = segmentar_estrutura(resultado, politica, papeis_por_id)
        blocos_conteudo = [s for s in segmentos if s.tipo == "bloco"]
        if len(blocos_conteudo) >= 2 and not any(s.tipo == "break" for s in segmentos):
            # Primeiro break comercial entra no meio da volta (entre Bloco 1 e Bloco 2).
            alvo_bloco = blocos_conteudo[0]
            pos = 0
            for seg in segmentos:
                pos += len(seg.itens)
                if seg is alvo_bloco:
                    break
            resultado[pos:pos] = lote
        else:
            resultado.extend(lote)
        adicionados.extend(lote)

    return resultado, adicionados


def _emoldurar_breaks_com_vinhetas(
    estrutura: list[str],
    tem_ida: bool,
    tem_volta: bool,
    papeis_por_id: dict[int, str],
) -> tuple[list[str], list[str]]:
    """Insere no máximo 1 ida_intervalo antes e 1 volta_intervalo depois de cada break comercial."""
    if not tem_ida and not tem_volta:
        return estrutura, []
    resultado = list(estrutura)
    inseridos: list[str] = []
    i = 0
    while i < len(resultado):
        if eh_patrocinador(resultado[i]):
            inicio = i
            while i < len(resultado) and eh_patrocinador(resultado[i]):
                i += 1
            fim = i
            if tem_ida:
                anterior = resultado[inicio - 1] if inicio > 0 else None
                if anterior is None or _papel_do_bloco_vinheta(anterior, papeis_por_id) != "ida_intervalo":
                    if anterior is None or not eh_vinheta(anterior):
                        slot = SLOT_POR_PAPEL["ida_intervalo"]
                        resultado.insert(inicio, slot)
                        inseridos.append(slot)
                        fim += 1
                        i += 1
            if tem_volta:
                proximo = resultado[fim] if fim < len(resultado) else None
                if proximo is None or _papel_do_bloco_vinheta(proximo, papeis_por_id) != "volta_intervalo":
                    if proximo is None or not eh_vinheta(proximo):
                        slot = SLOT_POR_PAPEL["volta_intervalo"]
                        resultado.insert(fim, slot)
                        inseridos.append(slot)
                        i += 1
            continue
        i += 1
    return resultado, inseridos


def _escolher_posicao_passagem_no_bloco(
    bloco_itens: list[str],
    evitar_apos_noticia: bool,
    tem_vinheta_antes_do_bloco: bool,
    tem_vinheta_depois_do_bloco: bool,
) -> int | None:
    """Escolhe 1 posição interna/de transição dentro de um bloco editorial sem colar em outra vinheta."""
    n = len(bloco_itens)
    if n == 0:
        return None
    # Preferência: entre o 1º e o 2º item (ou no meio), evitando bordas que encostem em outra vinheta.
    candidatos: list[int] = []
    if n >= 2:
        meio = n // 2
        candidatos.extend([meio, 1, n - 1])
    if not tem_vinheta_antes_do_bloco:
        candidatos.append(0)
    if not tem_vinheta_depois_do_bloco:
        candidatos.append(n)

    vistos: set[int] = set()
    for pos in candidatos:
        if pos in vistos or not 0 <= pos <= n:
            continue
        vistos.add(pos)
        if pos == 0 and tem_vinheta_antes_do_bloco:
            continue
        if pos == n and tem_vinheta_depois_do_bloco:
            continue
        if pos > 0 and eh_vinheta(bloco_itens[pos - 1]):
            continue
        if pos < n and eh_vinheta(bloco_itens[pos]):
            continue
        if evitar_apos_noticia and pos > 0 and _eh_noticia(bloco_itens[pos - 1]):
            continue
        return pos
    return None


def planejar_insercao_por_blocos(
    db: Session,
    account_id: int,
    programa: Programa,
    blocos: list[str],
    evitar_duplicados: bool = True,
    reconstruir_slots: bool = False,
) -> PlanoInsercaoPrograma:
    """Calcula a distribuição em padrão rádio comercial sem alterar o banco (usado em prévia e gravação)."""
    politica = politica_do_programa(programa)
    categorias = {
        c.id: c.nome
        for c in db.query(CategoriaVinheta).filter_by(account_id=account_id, tipo="biblioteca").all()
    }
    pool_existente, papeis_por_id, usos_por_id = _coletar_pool_existente(db, account_id, programa)

    vinheta_ids = [vid for b in blocos if (vid := id_vinheta_do_bloco(b)) is not None]
    vinhetas_map = (
        {
            v.id: v
            for v in db.query(BibliotecaAudioItem)
            .filter(BibliotecaAudioItem.account_id == account_id, BibliotecaAudioItem.id.in_(vinheta_ids))
            .all()
        }
        if vinheta_ids
        else {}
    )

    pool_adicionados: dict[str, list[int]] = {}
    pool_final: dict[str, list[int]] = {p: list(ids) for p, ids in pool_existente.items()}
    patrocinadores_req: list[str] = []
    ignorados: list[str] = []
    avisos: list[str] = []
    efeitos_ignorados = 0

    for bloco in blocos:
        limpo = bloco.strip()
        if not limpo:
            continue
        vid = id_vinheta_do_bloco(limpo)
        if vid is not None:
            item = vinhetas_map.get(vid)
            if item is None:
                continue
            papel = papel_efetivo(item, categorias.get(item.categoria_id))
            papeis_por_id[item.id] = papel
            usos_por_id[item.id] = getattr(item, "uso", "generica") or "generica"
            if papel == "efeito":
                efeitos_ignorados += 1
                ignorados.append(limpo)
                continue
            if item.id in pool_final[papel]:
                if evitar_duplicados:
                    ignorados.append(limpo)
                    continue
            else:
                pool_final[papel].append(item.id)
                pool_adicionados.setdefault(papel, []).append(item.id)
        elif eh_patrocinador(limpo):
            if limpo not in patrocinadores_req:
                patrocinadores_req.append(limpo)

    if efeitos_ignorados:
        avisos.append(
            f"{efeitos_ignorados} efeito(s) sonoro(s) não entram na grade automática — ficam disponíveis no cartwall do Ao Vivo."
        )

    usa_relogio = programa.relogio_hora is not None
    estrutura_atual = [b.strip() for b in (programa.estrutura_blocos or []) if b.strip()]
    adicionados_grade: list[str] = []

    if usa_relogio:
        # Com Relógio da Hora, vinhetas tocam via pool do relógio (abertura, passagem, intervalo e encerramento).
        # Apenas patrocinadores entram na lista de patrocinadores da estrutura para o relógio saber quais spots tocar.
        estrutura_proposta = list(estrutura_atual)
        existentes_pat = {b for b in estrutura_proposta if eh_patrocinador(b)}
        for pat in patrocinadores_req:
            if evitar_duplicados and pat in existentes_pat:
                ignorados.append(pat)
            else:
                estrutura_proposta.append(pat)
                existentes_pat.add(pat)
                adicionados_grade.append(pat)

        for papel, ids in pool_adicionados.items():
            for vid in ids:
                adicionados_grade.append(bloco_vinheta(vid))
        total_pool_novas = sum(len(ids) for ids in pool_adicionados.values())
        if total_pool_novas > 0:
            avisos.append(
                f"Programa usa Relógio da Hora: {total_pool_novas} vinheta(s) vinculada(s) à rotação automática do relógio (máximo 1 por bloco/etapa)."
            )
        blocos_resumo = segmentar_estrutura(estrutura_proposta, politica, papeis_por_id)
        return PlanoInsercaoPrograma(
            programa_id=programa.id,
            nome=programa.nome,
            usa_relogio=True,
            estrutura_blocos=estrutura_proposta,
            adicionados=adicionados_grade,
            ignorados=ignorados,
            pool_adicionados=pool_adicionados,
            pool_totais={p: len(ids) for p, ids in pool_final.items() if ids},
            blocos_resumo=blocos_resumo,
            avisos=avisos,
        )

    # Sem Relógio da Hora: estrutura_blocos em ciclo.
    estrutura = list(estrutura_atual) if estrutura_atual else roteiro_base(programa)

    # Garante que vinhetas fixas existentes na estrutura também estejam contabilizadas no pool quando houver rotação.
    pool_promovidos: dict[str, list[int]] = {}
    for b in estrutura:
        vid = id_vinheta_do_bloco(b)
        if vid is not None:
            papel = papeis_por_id.get(vid, "passagem")
            if papel in pool_final and vid not in pool_final[papel]:
                pool_final[papel].append(vid)
                pool_promovidos.setdefault(papel, []).append(vid)

    # 1. Abertura: no máximo 1 slot no índice 0. Se já existe vinheta fixa de abertura e há rotação (>1), promove para slot.
    if pool_adicionados.get("abertura") or (reconstruir_slots and pool_final.get("abertura")):
        tem_abertura_slot = SLOT_POR_PAPEL["abertura"] in estrutura
        indices_abertura_fixa = [
            idx for idx, b in enumerate(estrutura) if _papel_do_bloco_vinheta(b, papeis_por_id) == "abertura"
        ]
        if indices_abertura_fixa:
            if len(pool_final["abertura"]) > 1:
                estrutura[indices_abertura_fixa[0]] = SLOT_POR_PAPEL["abertura"]
                # Remove eventuais aberturas duplicadas antigas mantendo apenas 1.
                for idx_extra in reversed(indices_abertura_fixa[1:]):
                    estrutura.pop(idx_extra)
        elif not tem_abertura_slot:
            estrutura.insert(0, SLOT_POR_PAPEL["abertura"])
        adicionados_grade.extend(bloco_vinheta(vid) for vid in pool_adicionados.get("abertura", []))
        if len(pool_final["abertura"]) > 1:
            avisos.append(
                f"Abertura: {len(pool_final['abertura'])} vinhetas em rotação (toca 1 única vez no início de cada edição)."
            )

    # 2. Comerciais agrupados em breaks comerciais (entre blocos).
    existentes_pat = {b for b in estrutura if eh_patrocinador(b)}
    spots_para_inserir: list[str] = []
    for pat in patrocinadores_req:
        if evitar_duplicados and pat in existentes_pat:
            ignorados.append(pat)
        else:
            spots_para_inserir.append(pat)
            existentes_pat.add(pat)

    if spots_para_inserir:
        estrutura, pat_adicionados = _inserir_comerciais_em_breaks(
            estrutura, spots_para_inserir, politica, papeis_por_id
        )
        adicionados_grade.extend(pat_adicionados)

    # 3. Moldura de intervalo comercial (ida_intervalo e volta_intervalo).
    tem_break = any(eh_patrocinador(b) for b in estrutura)
    tem_ida = bool(pool_final["ida_intervalo"])
    tem_volta = bool(pool_final["volta_intervalo"])
    if pool_adicionados.get("ida_intervalo"):
        adicionados_grade.extend(bloco_vinheta(vid) for vid in pool_adicionados["ida_intervalo"])
    if pool_adicionados.get("volta_intervalo"):
        adicionados_grade.extend(bloco_vinheta(vid) for vid in pool_adicionados["volta_intervalo"])

    if tem_break and (tem_ida or tem_volta):
        estrutura, _ = _emoldurar_breaks_com_vinhetas(estrutura, tem_ida, tem_volta, papeis_por_id)
    elif (pool_adicionados.get("ida_intervalo") or pool_adicionados.get("volta_intervalo")) and not tem_break:
        avisos.append(
            "Vinheta(s) de ida/volta de intervalo salvas na rotação do programa; entram automaticamente quando houver intervalo comercial."
        )

    # 4. Passagens: no máximo 1 vinheta por bloco editorial; excedentes rodam em rotação no pool.
    if pool_adicionados.get("passagem") or (reconstruir_slots and pool_final.get("passagem")):
        # Se havia vinhetas fixas de passagem na estrutura e agora há >1 no pool, promove para slot rotativo
        # (garantindo no máximo 1 por bloco editorial).
        if len(pool_final["passagem"]) > 1:
            for idx, b in enumerate(estrutura):
                vid = id_vinheta_do_bloco(b)
                if vid is not None and papeis_por_id.get(vid, "passagem") == "passagem":
                    estrutura[idx] = SLOT_POR_PAPEL["passagem"]

        segmentos = segmentar_estrutura(estrutura, politica, papeis_por_id)
        passagens_atuais = sum(
            1
            for s in segmentos
            if s.tipo == "bloco"
            for item in s.itens
            if _papel_do_bloco_vinheta(item, papeis_por_id) == "passagem"
        )
        so_promocao = all(usos_por_id.get(vid, "generica") == "promocao" for vid in pool_final["passagem"])

        nova_estrutura: list[str] = []
        for idx_seg, seg in enumerate(segmentos):
            itens_seg = list(seg.itens)
            if (
                seg.tipo == "bloco"
                and seg.vinhetas_count == 0
                and passagens_atuais < politica.max_passagens_por_volta
            ):
                conteudo_bloco = [x for x in itens_seg if not eh_vinheta(x)]
                if len(conteudo_bloco) >= politica.min_conteudo_entre_passagens or (
                    passagens_atuais == 0 and len(conteudo_bloco) >= 1
                ):
                    seg_proximo = segmentos[idx_seg + 1] if idx_seg + 1 < len(segmentos) else None
                    tem_vinheta_antes = bool(nova_estrutura and eh_vinheta(nova_estrutura[-1]))
                    tem_vinheta_depois = bool(seg_proximo and seg_proximo.itens and eh_vinheta(seg_proximo.itens[0]))
                    # Evita também colar no wrap-around cíclico com a abertura do índice 0.
                    if idx_seg == len(segmentos) - 1 and nova_estrutura and eh_vinheta(nova_estrutura[0]):
                        tem_vinheta_depois = True
                    pos = _escolher_posicao_passagem_no_bloco(
                        itens_seg,
                        evitar_apos_noticia=so_promocao,
                        tem_vinheta_antes_do_bloco=tem_vinheta_antes,
                        tem_vinheta_depois_do_bloco=tem_vinheta_depois,
                    )
                    if pos is not None:
                        itens_seg.insert(pos, SLOT_POR_PAPEL["passagem"])
                        passagens_atuais += 1
            nova_estrutura.extend(itens_seg)

        estrutura = nova_estrutura
        adicionados_grade.extend(bloco_vinheta(vid) for vid in pool_adicionados.get("passagem", []))
        if len(pool_final["passagem"]) > passagens_atuais:
            avisos.append(
                f"Passagem: {len(pool_final['passagem'])} vinhetas em rotação distribuídas em {passagens_atuais} bloco(s) (máximo 1 vinheta por bloco)."
            )

    # 5. Encerramento: nunca entra em estrutura_blocos; toca 1 vez no final via pool.
    if pool_adicionados.get("encerramento"):
        adicionados_grade.extend(bloco_vinheta(vid) for vid in pool_adicionados["encerramento"])
        avisos.append(
            f"Encerramento: {len(pool_final['encerramento'])} vinheta(s) vinculada(s) ao fechamento do programa (nunca entra no loop do meio)."
        )

    blocos_resumo = segmentar_estrutura(estrutura, politica, papeis_por_id)
    return PlanoInsercaoPrograma(
        programa_id=programa.id,
        nome=programa.nome,
        usa_relogio=False,
        estrutura_blocos=estrutura,
        adicionados=adicionados_grade,
        ignorados=ignorados,
        pool_adicionados=pool_adicionados,
        pool_promovidos=pool_promovidos,
        pool_totais={p: len(ids) for p, ids in pool_final.items() if ids},
        blocos_resumo=blocos_resumo,
        avisos=avisos,
    )


def aplicar_insercao_por_blocos(
    db: Session,
    account_id: int,
    programa: Programa,
    blocos: list[str],
    evitar_duplicados: bool = True,
    reconstruir_slots: bool = False,
) -> PlanoInsercaoPrograma:
    """Executa ``planejar_insercao_por_blocos`` e persiste ``estrutura_blocos`` e ``programa_vinhetas`` (sem commit)."""
    plano = planejar_insercao_por_blocos(
        db,
        account_id,
        programa,
        blocos,
        evitar_duplicados=evitar_duplicados,
        reconstruir_slots=reconstruir_slots,
    )

    # Persiste vínculos novos no pool de rotação do programa (também garante inclusão das vinhetas fixas promovidas).
    existentes = {
        (v.biblioteca_audio_id, v.papel)
        for v in db.query(ProgramaVinheta).filter_by(programa_id=programa.id).all()
    }
    proxima_ordem = len(existentes)

    for origem_pool in (plano.pool_promovidos, plano.pool_adicionados):
        for papel, ids in origem_pool.items():
            for vid in ids:
                if (vid, papel) not in existentes:
                    db.add(
                        ProgramaVinheta(
                            programa_id=programa.id,
                            biblioteca_audio_id=vid,
                            papel=papel,
                            ordem=proxima_ordem,
                        )
                    )
                    existentes.add((vid, papel))
                    proxima_ordem += 1

    programa.estrutura_blocos = plano.estrutura_blocos
    flag_modified(programa, "estrutura_blocos")
    return plano


def reorganizar_estrutura_por_blocos(
    db: Session,
    account_id: int,
    programa: Programa,
) -> PlanoInsercaoPrograma:
    """Limpa vinhetas empilhadas/soltas da estrutura atual, move-as para o pool de rotação
    por papel (preenchendo `papel` inferido pela categoria em itens legados) e reconstrói a
    sequência no padrão rádio comercial (máximo 1 vinheta por bloco + breaks agrupados)."""
    categorias = {
        c.id: c.nome
        for c in db.query(CategoriaVinheta).filter_by(account_id=account_id, tipo="biblioteca").all()
    }
    estrutura_atual = [b.strip() for b in (programa.estrutura_blocos or []) if b.strip()]

    vinheta_ids: list[int] = []
    patrocinadores: list[str] = []
    conteudo_limpo: list[str] = []

    for bloco in estrutura_atual:
        vid = id_vinheta_do_bloco(bloco)
        if vid is not None:
            if vid not in vinheta_ids:
                vinheta_ids.append(vid)
            continue
        if eh_slot_vinheta(bloco) is not None:
            continue
        if eh_patrocinador(bloco):
            if bloco not in patrocinadores:
                patrocinadores.append(bloco)
            continue
        conteudo_limpo.append(bloco)

    # Inclui também vinhetas já presentes no pool manual e automáticas do programa.
    for vinculo in (
        db.query(ProgramaVinheta)
        .filter_by(programa_id=programa.id)
        .order_by(ProgramaVinheta.ordem.asc(), ProgramaVinheta.id.asc())
        .all()
    ):
        if vinculo.biblioteca_audio_id not in vinheta_ids:
            vinheta_ids.append(vinculo.biblioteca_audio_id)

    for auto in (
        db.query(BibliotecaAudioItem)
        .filter_by(account_id=account_id, programa_id=programa.id, origem="auto", ativo=True)
        .order_by(BibliotecaAudioItem.id.asc())
        .all()
    ):
        if auto.id not in vinheta_ids:
            vinheta_ids.append(auto.id)

    # Preenche `papel` inferido pela categoria nos itens legados (papel=None) para refletir em /vinhetagem.
    if vinheta_ids:
        itens_db = (
            db.query(BibliotecaAudioItem)
            .filter(BibliotecaAudioItem.account_id == account_id, BibliotecaAudioItem.id.in_(vinheta_ids))
            .all()
        )
        ativos_por_id = {item.id: item for item in itens_db if item.ativo}
        for item in ativos_por_id.values():
            if item.papel is None:
                item.papel = papel_efetivo(item, categorias.get(item.categoria_id))
        vinheta_ids = [vid for vid in vinheta_ids if vid in ativos_por_id]

    # Limpa estrutura e pool antigos para reconstruir sem duplicatas nem excesso por bloco.
    db.query(ProgramaVinheta).filter_by(programa_id=programa.id).delete(synchronize_session=False)
    programa.estrutura_blocos = conteudo_limpo
    flag_modified(programa, "estrutura_blocos")

    blocos_reconstruir = [bloco_vinheta(vid) for vid in vinheta_ids] + patrocinadores
    return aplicar_insercao_por_blocos(
        db,
        account_id,
        programa,
        blocos_reconstruir,
        evitar_duplicados=True,
        reconstruir_slots=True,
    )


def remover_vinhetas_das_estruturas(db: Session, account_id: int, vinheta_ids: list[int]) -> None:
    """Tira "vinheta:<id>" de toda estrutura_blocos da conta -- sem isso o ao vivo tentaria
    tocar uma vinheta que nao existe mais."""
    if not vinheta_ids:
        return
    blocos = {bloco_vinheta(i) for i in vinheta_ids}
    programas = (
        db.query(Programa)
        .join(RadioConfig, Programa.radio_config_id == RadioConfig.id)
        .filter(RadioConfig.account_id == account_id)
        .all()
    )
    for programa in programas:
        estrutura = programa.estrutura_blocos or []
        nova = [b for b in estrutura if b.strip() not in blocos]
        if len(nova) != len(estrutura):
            programa.estrutura_blocos = nova
            flag_modified(programa, "estrutura_blocos")
