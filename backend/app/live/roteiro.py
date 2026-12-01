"""Decisão do bloco do ao vivo (F3): qual é o próximo bloco e se ele sai pronto (vinheta ou patrocinador).

Extraído de app/live/router.py::gerar_proxima_fala sem mudar a ordem das decisões: relógio da hora (F1) ou
estrutura de blocos, laço de vinhetas desativadas, patrocinador, notícia sem fonte que vira música e assunto
esgotado. As funções do router (classificação de bloco, relógio, banco) entram pelas portas
(app.live.portas), então este módulo não importa o router.
"""

import dataclasses
import logging
import re
from typing import Any

from sqlalchemy.orm import Session

from app.live.formatos import Formato, formato_do_programa, formato_pelo_booleano
from app.live.portas import PortasEmissao
from app.live.prompts import _CATEGORIAS_NOTICIA_LIKE
from app.live.relogio import ConfigRelogio, Plano, duracao_musica_s, marcar_ultima_musica

logger = logging.getLogger("radialista.live")


def _uma_vez(funcao):
    """`funcao()` calculada na primeira chamada e reaproveitada nas seguintes (o roteiro sorteia)."""
    guardado: list = []

    def chamar():
        if not guardado:
            guardado.append(funcao())
        return guardado[0]

    return chamar

_PATROCINADOR_RE = re.compile(r"^patrocinador:(\d+)$")
_VINHETA_RE = re.compile(r"^vinheta:(\d+)$")

# Quantos minutos antes do horario_fim do programa a fala vira encerramento
# em vez de seguir o roteiro normal.
_LIMIAR_ENCERRAMENTO_MIN = 3


@dataclasses.dataclass(frozen=True)
class EntradaEmissao:
    """O que chega em POST /proxima, já com o programa, a voz e o ritmo resolvidos pelo router."""

    request_id: str
    db: Session
    account: Any
    radialista: Any
    programa: Any
    dados: Any                      # LiveProgramRequest
    total_falas: int
    formato_musical: bool           # derivado do formato (D12 da F6); aceito na construção por compatibilidade
    voz_programa: Any
    ritmos_voz: Any                 # app.live.ritmo_voz.RitmosVoz
    cfg_relogio: ConfigRelogio
    # F6: formato do catálogo (app.live.formatos). Sem ele, o booleano escolhe o musical ou o padrão.
    formato: Formato | None = None

    def __post_init__(self):
        formato = self.formato if self.formato is not None else formato_pelo_booleano(self.formato_musical)
        object.__setattr__(self, "formato", formato)
        object.__setattr__(self, "formato_musical", formato.comportamento.ciclo == "musical")


@dataclasses.dataclass(frozen=True)
class DecisaoBloco:
    tipo: str
    categoria: str
    plano: Plano | None
    preset_relogio: str | None
    inicio_previsto_aceito: bool
    primeira_fala: bool
    passos_roteiro: int
    ultima_categoria: str | None
    # "painel" (inicio_previsto aceito), "estimado" (painel antigo, cadeia no servidor) ou "agora".
    origem_instante: str = "agora"
    musica_relogio: Any = None      # MusicaEncontrada da etapa de música do relógio
    buscou_musica_relogio: bool = False
    assunto: Any = None             # AssuntoConversa do banco de assuntos (comentário)
    # Sem relógio, perto do fim e sem inicio_previsto (painel antigo): ocorrência onde o bloco entra na cadeia.
    cadeia_sem_relogio: Any = None
    # Bloco pronto, sem LLM: o router serializa a resposta.
    vinheta: Any = None
    patrocinador: Any = None


def tipo_na_posicao(programa, posicao: int, categoria_de) -> str:
    """Tipo do bloco na posição `posicao` do roteiro, como app.live.router._tipo_proximo_bloco, mas puro: sem o
    comentário extra sorteado de `ia_pode_adicionar_blocos` (que consome o `random`) e sem a troca de abertura
    fora de lugar (que depende do bloco anterior). Usado pela agenda de promessas sem relógio (F4). O ciclo e o
    roteiro com a estrutura vazia são os do formato do programa (F6)."""
    from app.util.texto import sem_acento

    formato = formato_do_programa(programa)
    estrutura = [t.strip() for t in (programa.estrutura_blocos or []) if t.strip()]
    if formato.comportamento.ciclo == "musical":
        if posicao == 0:
            return "abertura"
        roteiro = [t for t in estrutura if sem_acento(t.lower()) != "abertura" and categoria_de(t) != "encerramento"] \
            or list(formato.roteiro_padrao)
        return roteiro[(posicao - 1) % len(roteiro)]
    customizado = [t for t in estrutura if categoria_de(t) != "encerramento"]
    if not customizado:
        roteiro = formato.roteiro_padrao
        return "abertura" if posicao == 0 else roteiro[(posicao - 1) % len(roteiro)]
    return customizado[posicao % len(customizado)]


def vinheta_bloqueada_pela_natureza(vinheta: Any, ultima_categoria: str | None) -> bool:
    """Promocao (F10) nunca entra colada a bloco de noticia: se o bloco anterior e' de noticia, a vinheta de
    promocao e' pulada e o roteiro segue. Vinheta generica nao e' afetada."""
    return getattr(vinheta, "uso", "generica") == "promocao" and ultima_categoria in _CATEGORIAS_NOTICIA_LIKE


def vinheta_permitida_no_momento(vinheta: Any, historico: list[str], total_falas: int) -> bool:
    """Restringe as três vinhetas automáticas ao papel editorial cadastrado.

    ``estrutura_blocos`` roda em ciclo; por isso uma peça de abertura gravada no primeiro
    índice voltava no meio da hora e dizia que o programa estava começando. A abertura só
    pode tocar na largada (antes da primeira fala ou logo depois da fala de abertura no
    formato musical), a passagem nunca abre o programa e o encerramento só é anexado pelo
    fluxo dedicado de encerramento no router.
    """
    papel = getattr(vinheta, "papel", None)
    if papel == "encerramento":
        return False
    if papel == "abertura":
        if not historico and total_falas == 0:
            return True
        return total_falas == 1 and len(historico) == 1 and historico[0].startswith("abertura:")
    if papel == "passagem":
        return bool(historico) or total_falas > 0
    return True


def decidir_bloco(entrada: EntradaEmissao, portas: PortasEmissao) -> DecisaoBloco:
    db, account, radialista, programa = entrada.db, entrada.account, entrada.radialista, entrada.programa
    historico = entrada.dados.historico
    total_falas = entrada.total_falas
    ultima_categoria = portas.ultima_categoria_bloco(historico)
    ja_encerrou = any(linha.startswith("encerramento:") for linha in historico)
    # Relogio da hora (F1): com programa.relogio_hora, o tipo do bloco vem da etapa do relogio no horario
    # previsto de ir ao ar (dados.inicio_previsto), nao da posicao na estrutura_blocos.
    plano, inicio_previsto_aceito, preset_relogio, origem_instante = portas.planejar_relogio(
        db, account, radialista, programa, entrada.dados, formato=entrada.formato,
        ultima_categoria=ultima_categoria, ja_encerrou=ja_encerrou, cfg=entrada.cfg_relogio,
    )
    musica_relogio, buscou_musica_relogio, cadeia_sem_relogio = None, False, None
    tipo_roteiro = None
    if plano is None:
        # Sem relógio: na zona final, o fechamento decide de trás para frente até o encerramento, pelo horário em
        # que o bloco vai ao ar. O tipo do roteiro só é sorteado uma vez, e só quando preciso.
        tipo_roteiro = _uma_vez(lambda: portas.tipo_proximo_bloco(programa, total_falas, ultima_categoria))
        plano, aceito_fim, origem_fim, cadeia_sem_relogio = portas.planejar_fechamento(
            db, account, radialista, programa, entrada.dados, formato=entrada.formato, tipo_roteiro=tipo_roteiro,
            ultima_categoria=ultima_categoria, ja_encerrou=ja_encerrou, cfg=entrada.cfg_relogio,
        )
        if plano is not None:
            inicio_previsto_aceito, origem_instante = aceito_fim, origem_fim
    if plano is not None:
        plano, musica_relogio, buscou_musica_relogio = portas.resolver_musica_do_relogio(
            db, radialista, programa, plano, account.atendimento_ouvinte_ativo,
        )
        if musica_relogio is not None:
            plano = marcar_ultima_musica(plano, duracao_musica_s(musica_relogio, entrada.cfg_relogio),
                                         entrada.formato, entrada.cfg_relogio)
        tipo = plano.tipo_bloco
    else:
        perto_do_fim = portas.minutos_restantes(programa, radialista.timezone) <= _LIMIAR_ENCERRAMENTO_MIN
        if perto_do_fim and not ja_encerrou:
            # Sem horário previsto da ocorrência (transmissão fora da grade): a estrutura roda em loop até chegar
            # perto do horario_fim pelo relógio de parede e gera a fala de encerramento.
            tipo = "encerramento"
        else:
            tipo = tipo_roteiro()
    primeira_fala = plano.primeira if plano is not None else total_falas == 0
    comum = dict(plano=plano, preset_relogio=preset_relogio, inicio_previsto_aceito=inicio_previsto_aceito,
                 primeira_fala=primeira_fala, ultima_categoria=ultima_categoria, origem_instante=origem_instante,
                 cadeia_sem_relogio=cadeia_sem_relogio)

    # Vinheta (tratada ANTES da categoria: "vinheta:12" nunca vai pra classificacao por LLM nem pro cache do
    # Redis). Conteudo fixo -- sem LLM. Vinheta desativada/sem conteudo pula pro proximo bloco do roteiro.
    passos_roteiro = 1
    while _VINHETA_RE.match(tipo):
        vinheta = portas.buscar_vinheta_ativa(db, account, tipo)
        texto_vinheta = ((vinheta.texto or "").strip() if vinheta is not None else "")
        if (vinheta is not None and (vinheta.audio_path or texto_vinheta)
                and vinheta_permitida_no_momento(vinheta, historico, total_falas)
                and not vinheta_bloqueada_pela_natureza(vinheta, ultima_categoria)):
            return DecisaoBloco(tipo="vinheta", categoria="vinheta", passos_roteiro=passos_roteiro, vinheta=vinheta,
                                **comum)
        if plano is not None:
            tipo = "identificacao"  # peca do relogio indisponivel: identificacao curta no lugar
            break
        if passos_roteiro > len(programa.estrutura_blocos or []):
            tipo = "comentario"  # roteiro inteiro de vinhetas mortas -- nao trava o ao vivo
            break
        tipo = portas.tipo_proximo_bloco(programa, total_falas + passos_roteiro, ultima_categoria)
        passos_roteiro += 1

    if _PATROCINADOR_RE.match(tipo):
        patrocinador = portas.buscar_patrocinador_ativo(db, account, tipo)
        if patrocinador is not None:
            # Conteudo de patrocinador e fixo (contrato comercial) -- nunca passa pelo LLM.
            return DecisaoBloco(tipo="patrocinador", categoria="patrocinador", passos_roteiro=passos_roteiro,
                                patrocinador=patrocinador, **comum)
        tipo = "comentario"  # patrocinador excluido/desativado -- nao trava o ao vivo

    categoria = portas.categoria_bloco(tipo)
    if categoria in _CATEGORIAS_NOTICIA_LIKE and (
        getattr(programa, "dose_noticia", "jornalistica") == "nenhuma"
        or not (
            programa.pode_pesquisar or programa.tipos_noticias or programa.fontes_noticias
            or tipo in (programa.estrutura_blocos or [])
        )
    ):
        # Sem fonte de noticia configurada (ou dose_noticia="nenhuma"): nao arrisca fala vaga, toca musica.
        tipo = "musica"
        categoria = "musica"

    # Banco de assuntos: busca o proximo assunto ANTES de montar o resto do prompt, porque a cascata pode mudar
    # o tipo do bloco. So' vira musica quando o pipeline de assunto e' comprovadamente ativo pra este programa e
    # mesmo assim esgotou nesta sessao.
    assunto = None
    if categoria == "comentario":
        assunto = portas.proximo_assunto(db, programa)
        # Com relogio a etapa e' de fala: comentario livre em vez de virar musica fora do teto.
        if assunto is None and not programa.assuntos_ao_vivo and plano is None \
                and portas.pipeline_tem_estoque(db, programa.id):
            logger.warning("live_assunto_esgotado_vira_musica programa_id=%s", programa.id)
            tipo = "musica"
            categoria = "musica"

    return DecisaoBloco(tipo=tipo, categoria=categoria, passos_roteiro=passos_roteiro,
                        musica_relogio=musica_relogio, buscou_musica_relogio=buscou_musica_relogio, assunto=assunto,
                        **comum)
