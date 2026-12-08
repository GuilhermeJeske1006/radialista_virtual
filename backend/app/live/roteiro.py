"""Decisão do bloco do ao vivo (F3): qual é o próximo bloco e se ele sai pronto (vinheta ou patrocinador).

Extraído de app/live/router.py::gerar_proxima_fala sem mudar a ordem das decisões: relógio da hora (F1) ou
estrutura de blocos, laço de vinhetas desativadas, patrocinador, notícia sem fonte que vira música e assunto
esgotado. As funções do router (classificação de bloco, relógio, banco) entram pelas portas
(app.live.portas), então este módulo não importa o router.
"""

import dataclasses
import datetime
import logging
import re
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.live.formatos import ID_CURADO, Formato, formato_do_programa, formato_pelo_booleano
from app.live.portas import PortasEmissao
from app.live.prompts import _CATEGORIAS_NOTICIA_LIKE
from app.live.relogio import ConfigRelogio, Plano, duracao_musica_s, marcar_ultima_musica
from app.models.canal_whatsapp import BlocoReproduzido
from app.models.fila_ao_vivo import FilaAoVivo
from app.vinhetas.rotacao import selecionar_vinheta_rotacao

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
_VINHETA_RE = re.compile(r"^vinheta:(\d+|abertura|passagem|ida_intervalo|volta_intervalo)$")
_VINHETA_SLOT_RE = re.compile(r"^vinheta:(abertura|passagem|ida_intervalo|volta_intervalo)$")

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
    if papel in ("encerramento", "efeito"):
        return False
    if papel == "abertura":
        if not historico and total_falas == 0:
            return True
        return total_falas == 1 and len(historico) == 1 and historico[0].startswith("abertura:")
    if papel in ("passagem", "ida_intervalo", "volta_intervalo"):
        return bool(historico) or total_falas > 0
    return True


def _antecipa_demais(plano: Plano, cfg: ConfigRelogio) -> bool:
    return (plano.etapa.hard_time
            and (plano.etapa.inicio - plano.instante).total_seconds() > cfg.adiantamento_max_s)


def _atingiu_limite_de_falas(historico: list[str]) -> bool:
    falas = 0
    for linha in reversed(historico):
        if "[Música(s) tocada(s) nesse bloco:" in linha:
            break
        tipo, _, texto = linha.partition(":")
        if tipo not in ("vinheta", "patrocinador", "pausa") and texto.strip():
            falas += 1
            if falas == 2:
                return True
    return False


def _chamadas_esgotadas(entrada: EntradaEmissao) -> bool:
    """Depois de dois convites sem resposta na edição, preserva a janela para conteúdo musical.

    Um pedido autorizado na fila reabre a participação; só blocos que começaram a tocar contam.
    """
    db, programa = entrada.db, entrada.programa
    if db.query(FilaAoVivo.id).filter(FilaAoVivo.programa_id == programa.id,
            FilaAoVivo.estado == "em_fila", FilaAoVivo.texto_autorizado != "").first():
        return False
    dia = datetime.datetime.now(ZoneInfo(entrada.radialista.timezone)).date()
    ocorrencia = f"{programa.id}:{dia.isoformat()}"
    chamadas = db.query(BlocoReproduzido.id).filter(BlocoReproduzido.programa_id == programa.id,
        BlocoReproduzido.ocorrencia == ocorrencia, BlocoReproduzido.tipo == "chamada_ouvinte",
        BlocoReproduzido.reproducao["inicio_em"].as_string() != "").count()
    return chamadas >= 2


def _vinheta_disponivel(entrada: EntradaEmissao, portas: PortasEmissao, rotulo: str,
                        ultima_categoria: str | None, *, bloquear_consecutiva: bool = False):
    if bloquear_consecutiva and ultima_categoria == "vinheta":
        return None
    slot = _VINHETA_SLOT_RE.match(rotulo.strip())
    if slot is not None:
        papel = slot.group(1)
        return selecionar_vinheta_rotacao(
            entrada.db,
            entrada.account.id,
            entrada.programa.id,
            papel,
            filtro=lambda v: (
                vinheta_permitida_no_momento(v, entrada.dados.historico, entrada.total_falas)
                and not vinheta_bloqueada_pela_natureza(v, ultima_categoria)
            ),
            passo_fallback=entrada.total_falas,
        )
    vinheta = portas.buscar_vinheta_ativa(entrada.db, entrada.account, rotulo)
    if (vinheta is not None and (vinheta.audio_path or (vinheta.texto or "").strip())
            and vinheta_permitida_no_momento(vinheta, entrada.dados.historico, entrada.total_falas)
            and not vinheta_bloqueada_pela_natureza(vinheta, ultima_categoria)):
        return vinheta
    return None


def reserva_sem_relogio(entrada: EntradaEmissao, portas: PortasEmissao, decisao: DecisaoBloco) -> DecisaoBloco:
    """Encontra a próxima vinheta da estrutura ou ocupa só o bloco falho com a reserva."""
    programa = entrada.programa
    estrutura = programa.estrutura_blocos or []
    posicao = entrada.total_falas + decisao.passos_roteiro
    if any(_VINHETA_RE.match(rotulo.strip()) for rotulo in estrutura):
        for pular in range(len(estrutura) - 1):
            rotulo = tipo_na_posicao(programa, posicao + pular, portas.categoria_bloco)
            if _PATROCINADOR_RE.match(rotulo):
                break
            if not _VINHETA_RE.match(rotulo):
                continue
            vinheta = _vinheta_disponivel(entrada, portas, rotulo, decisao.ultima_categoria)
            if vinheta is not None:
                return dataclasses.replace(decisao, tipo="vinheta", categoria="vinheta", vinheta=vinheta,
                                           passos_roteiro=decisao.passos_roteiro + pular + 1)
    pecas = portas.pecas_do_relogio(entrada.db, entrada.account, programa, entrada.cfg_relogio.wpm)
    for peca in pecas.vinhetas_passagem:
        vinheta = _vinheta_disponivel(entrada, portas, f"vinheta:{peca.id}", decisao.ultima_categoria)
        if vinheta is not None:
            return dataclasses.replace(decisao, tipo="vinheta", categoria="vinheta", vinheta=vinheta)
    return dataclasses.replace(decisao, tipo="pausa", categoria="pausa")


def decidir_bloco(entrada: EntradaEmissao, portas: PortasEmissao, *,
                 busca_musical_falhou: DecisaoBloco | None = None) -> DecisaoBloco:
    db, account, radialista, programa = entrada.db, entrada.account, entrada.radialista, entrada.programa
    historico = entrada.dados.historico
    total_falas = entrada.total_falas
    ultima_categoria = portas.ultima_categoria_bloco(historico)
    ja_encerrou = any(linha.startswith("encerramento:") for linha in historico)
    # Relogio da hora (F1): com programa.relogio_hora, o tipo do bloco vem da etapa do relogio no horario
    # previsto de ir ao ar (dados.inicio_previsto), nao da posicao na estrutura_blocos.
    if busca_musical_falhou is None:
        plano, inicio_previsto_aceito, preset_relogio, origem_instante = portas.planejar_relogio(
            db, account, radialista, programa, entrada.dados, formato=entrada.formato,
            ultima_categoria=ultima_categoria, ja_encerrou=ja_encerrou, cfg=entrada.cfg_relogio,
        )
    else:
        plano = busca_musical_falhou.plano
        inicio_previsto_aceito = busca_musical_falhou.inicio_previsto_aceito
        preset_relogio = busca_musical_falhou.preset_relogio
        origem_instante = busca_musical_falhou.origem_instante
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
    cabia_uma_faixa = False
    if plano is not None:
        cabia_uma_faixa = (plano.acao == "musica"
                           and (plano.duracao_max_musica_s or 0) >= entrada.cfg_relogio.musica_duracao_min_s)
        plano, musica_relogio, buscou_musica_relogio = portas.resolver_musica_do_relogio(
            db, radialista, programa, plano, account.atendimento_ouvinte_ativo,
            primeira_busca_falhou=busca_musical_falhou is not None,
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
    sem_faixa = buscou_musica_relogio and musica_relogio is None
    curado = entrada.formato.id == ID_CURADO
    # Sobra curta demais para qualquer faixa é o andamento normal da grade (segue a alternativa do plano);
    # falta de faixa é quando cabia uma música inteira, ou a cadeia acabou sem sair da música.
    faltou_faixa = curado and sem_faixa and (plano.acao == "musica" or cabia_uma_faixa)
    if faltou_faixa and plano.acao != "musica" and _antecipa_demais(plano, entrada.cfg_relogio):
        # Falta de faixa não puxa intervalo, quadro nem encerramento minutos antes: a cama segura o
        # espaço e o próximo bloco procura faixa de novo.
        pausa = dataclasses.replace(plano, acao="reserva", tipo_bloco="pausa", orcamento_s=None,
                                    palavras_max=None, chave_estado=None, forcado=False)
        return DecisaoBloco(tipo="pausa", categoria="pausa", passos_roteiro=1, **{**comum, "plano": pausa})

    # Vinheta (tratada ANTES da categoria: "vinheta:12" nunca vai pra classificacao por LLM nem pro cache do
    # Redis). Conteudo fixo -- sem LLM. Vinheta desativada/sem conteudo pula pro proximo bloco do roteiro.
    passos_roteiro = 1
    while _VINHETA_RE.match(tipo):
        vinheta = _vinheta_disponivel(
            entrada, portas, tipo, ultima_categoria, bloquear_consecutiva=(plano is None)
        )
        if vinheta is not None:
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

    limite_de_falas = curado and _atingiu_limite_de_falas(historico)
    if plano is not None and tipo != "encerramento" and (
        # "adiantamento" é o conteúdo de hora marcada entrando antes: vai ao ar como está.
        (faltou_faixa and plano.acao != "adiantamento")
        or (limite_de_falas and plano.acao != "musica")
    ):
        # Se a cadeia chegou a uma fala, usa uma passagem que caiba, ou deixa a cama tocar.
        # A fala seguinte continua na grade se a reserva só substituiu a música. Já a reserva e o
        # preenchimento antes de uma hora marcada são gastos aqui, senão a passagem se repete até ela.
        if limite_de_falas:
            chave = plano.chave_estado or plano.etapa.chave
        else:
            chave = plano.chave_estado if plano.acao == "reserva" else None
        plano_reserva = dataclasses.replace(
            plano, acao="reserva", tipo_bloco="pausa", orcamento_s=None, palavras_max=None, chave_estado=chave,
        )
        cfg = entrada.cfg_relogio
        pecas = portas.pecas_do_relogio(db, account, programa, cfg.wpm)
        for peca in pecas.vinhetas_passagem:
            if plano.espaco_s is not None and peca.duracao_s > plano.espaco_s + cfg.folga_teto_s:
                continue
            rotulo = f"vinheta:{peca.id}"
            vinheta = _vinheta_disponivel(entrada, portas, rotulo, ultima_categoria)
            if vinheta is not None:
                comum["plano"] = dataclasses.replace(plano_reserva, tipo_bloco=rotulo)
                return DecisaoBloco(tipo="vinheta", categoria="vinheta", passos_roteiro=passos_roteiro,
                                    vinheta=vinheta, **comum)
        comum["plano"] = plano_reserva
        return DecisaoBloco(tipo="pausa", categoria="pausa", passos_roteiro=passos_roteiro, **comum)

    categoria = portas.categoria_bloco(tipo)
    if curado and categoria == "chamada_ouvinte" and _chamadas_esgotadas(entrada):
        tipo = categoria = "comentario"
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

    decisao = DecisaoBloco(tipo=tipo, categoria=categoria, passos_roteiro=passos_roteiro,
                          musica_relogio=musica_relogio, buscou_musica_relogio=buscou_musica_relogio, assunto=assunto,
                          **comum)
    if plano is None and limite_de_falas and categoria not in ("musica", "encerramento"):
        return reserva_sem_relogio(entrada, portas, decisao)
    return decisao
