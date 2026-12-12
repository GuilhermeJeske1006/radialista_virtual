import datetime
import logging
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, status
from pydantic import BaseModel, Field, ValidationError, ValidatorFunctionWrapHandler, field_validator
from pydantic_core import PydanticCustomError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.live.pecas_reserva import aprovar, normalizar_pecas
from app.live.bancada import validar_papel_bancada
from app.live.cortes import cortes_do_as_run
from app.live.revisao import RevisaoInvalida, decidir_no_banco, expirar_vencidas
from app.live.relatorio_programa import montar_relatorio
from app.auth.dependencies import get_current_account
from app.db.database import get_db
from app.guardrails.http_rate_limit import limite_atingido, registrar_consumo
from app.llm.config_generator import (
    ajustar_configuracao_ia,
    ajustar_programa_ia,
    gerar_configuracao_ia,
    gerar_persona_ia,
    gerar_programa_ia,
    programas_existentes_do_roster,
    reparar_configuracao_ia,
    reparar_programa_ia,
)
from app.llm.tipos_radio import TIPOS_RADIO, tipo_radio_valido
from app.live.formatos import FORMATOS, ids_aceitos
from app.live.persona import Persona, persona_ou_none
from app.live.relogio import PRESETS_INFO, RelogioHora, TotaisRelogio, mensagens_de_erro, totais
from app.models.account import Account
from app.models.assunto_programa import AssuntoPrograma
from app.models.biblioteca_audio import BibliotecaAudioItem
from app.models.categoria_vinheta import CategoriaVinheta
from app.models.fila_ao_vivo import FilaAoVivo
from app.models.fonte_noticia import FonteNoticia
from app.models.geracao_ia import GeracaoIA
from app.models.interaction_log import InteractionLog
from app.models.musica_historico import MusicaHistorico
from app.models.noticia_historico import NoticiaHistorico
from app.models.patrocinador import Patrocinador
from app.models.programa import Programa
from app.models.programa_radialista import ProgramaRadialista
from app.models.programa_vinheta import ProgramaVinheta
from app.models.promessa_no_ar import PromessaNoAr
from app.models.as_run_evento import AsRunEvento
from app.models.fala_em_revisao import FalaEmRevisao
from app.models.radio_config import RadioConfig
from app.models.tema_historico import TemaHistorico
from app.news.seeds_fontes import criar_seeds_fontes
from app.news.descoberta import DescobertaFontes, PerfilFontes, descobrir_fontes, preencher_fontes_programa
from app.billing.limites import limite_agentes_efetivo, limite_radialistas_por_programa
from app.tts.voices import validar_voz_ou_400
from app.vinhetas.estrutura import (
    ModoInsercao,
    aplicar_insercao_por_blocos,
    inserir_blocos_na_estrutura,
    planejar_insercao_por_blocos,
    reorganizar_estrutura_por_blocos,
    segmentar_estrutura,
)
from app.vinhetas.politica import PAPEIS_POOL, papel_efetivo, politica_do_programa
from app.vinhetas.servico import criar_vinhetas_com_seguranca, excluir_dados_do_programa

logger = logging.getLogger("radialista.config")

router = APIRouter(prefix="/config", tags=["config"])


class RadialistaRequest(BaseModel):
    nome_locutor: str
    personalidade: str = ""
    biografia: str = ""
    tracos_marcantes: list[str] = Field(default_factory=list)
    fatos_do_dia: list[str] = Field(default_factory=list)
    voz_id: str | None = None
    timezone: str = "America/Sao_Paulo"
    resposta_automatica_whatsapp: bool = False


class RadialistaResponse(RadialistaRequest):
    id: int
    ativo: bool

    model_config = {"from_attributes": True}


class ConhecimentoLocal(BaseModel):
    """Conhecimento local estruturado do lugar onde a rádio fica -- dado de configuração
    preenchido manualmente pelo dono da rádio, nunca gerado por IA/pesquisa (ver
    Account.conhecimento_local)."""

    # Bairro onde a rádio fica: o "aqui" do locutor. Vazio = tirado do endereço (app.localizacao.bairro_da_sede).
    bairro_sede: str = ""
    bairros: list[str] = Field(default_factory=list)
    pontos_referencia: list[str] = Field(default_factory=list)
    eventos_recorrentes: list[str] = Field(default_factory=list)
    expressoes_regionais: list[str] = Field(default_factory=list)
    gentilico: str = ""


class BibliaRadio(BaseModel):
    """História, rotina real e grade da rádio -- dado de configuração preenchido manualmente
    pelo dono da rádio, nunca gerado por IA/pesquisa (ver Account.biblia_radio)."""

    historia: str = ""
    rotina: list[str] = Field(default_factory=list)
    programas_grade: list[str] = Field(default_factory=list)
    # Colegas que existem na rádio mas não estão ao vivo (técnico de som, comercial, outro
    # locutor da grade) -- diferente do roster (ParticipantePrograma), que é só quem apresenta.
    equipe: list[str] = Field(default_factory=list)
    # Pequenos hábitos operacionais reais ("confere trânsito antes de entrar no ar").
    habitos_trabalho: list[str] = Field(default_factory=list)


class RadioContaRequest(BaseModel):
    nome_radio: str = ""
    slogan: str = ""
    frequencia: str = ""
    telefone: str = ""
    endereco: str = ""
    cidade: str = ""
    tipo_radio: str = ""
    conhecimento_local: ConhecimentoLocal = Field(default_factory=ConhecimentoLocal)
    biblia_radio: BibliaRadio = Field(default_factory=BibliaRadio)
    # F9 (app.tts.glossario): glossário de pronúncia da rádio. Gravado inteiro pelo PUT, como os demais campos.
    glossario_pronuncia: dict[str, str] = Field(default_factory=dict)

    @field_validator("glossario_pronuncia")
    @classmethod
    def _glossario_limpo(cls, valor: dict[str, str]) -> dict[str, str]:
        from app.tts.glossario import MAX_TERMOS_RADIO, normalizar_glossario

        try:
            return normalizar_glossario(valor, MAX_TERMOS_RADIO)
        except ValueError as erro:
            raise ValueError(f"glossário de pronúncia: {erro}") from erro


class RadioContaResponse(RadioContaRequest):
    wuzapi_token: str | None

    model_config = {"from_attributes": True}


class TipoRadioResponse(BaseModel):
    value: str
    label: str


class FeriadoMunicipal(BaseModel):
    data: str  # "MM-DD"
    nome: str


class ProgramaRequest(BaseModel):
    nome: str
    descricao: str = ""
    dias_semana: list[int] = Field(default_factory=list)
    data_especifica: datetime.date | None = None
    horario_inicio: datetime.time
    horario_fim: datetime.time
    ativo: bool = True

    tom: str
    topicos_permitidos: list[str] = Field(default_factory=list)
    topicos_proibidos: list[str] = Field(default_factory=list)
    mensagem_saudacao: str = ""
    mensagem_recusa: str = ""
    limite_mensagens_hora: int = 1000

    estrutura_blocos: list[str] = Field(default_factory=list)
    # Formato do programa (catálogo app.live.formatos, F6): padrao, os ids implementados e os aliases. O valor
    # gravado não é reescrito (D2): o alias musical_companhia continua aceito e ecoado.
    perfil_programacao: str = "padrao"
    ia_pode_adicionar_blocos: bool = True

    generos_musicais: list[str] = Field(default_factory=list)
    musicas_permitidas: list[str] = Field(default_factory=list)
    musicas_bloqueadas: list[str] = Field(default_factory=list)
    criterios_busca_musicas: str = ""
    musica_fundo_escolhida: str = ""

    assuntos_ao_vivo: list[str] = Field(default_factory=list)
    quadros_fixos: dict[str, list[str]] = Field(default_factory=dict)
    feriados_municipais: list[FeriadoMunicipal] = Field(default_factory=list)
    tipos_noticias: list[str] = Field(default_factory=list)
    fontes_noticias: list[str] = Field(default_factory=list)

    pode_pesquisar: bool = False
    fontes_pesquisa: list[str] = Field(default_factory=list)
    instrucoes_pesquisa: str = ""

    # Ver Fase 4/5 do plano de jornalismo (app.models.programa.Programa) -- preset de criacao e
    # dosagem de noticia, respectivamente. So preenchem campos/comportamento, o usuario continua
    # livre pra editar o resto do programa manualmente depois.
    perfil: Literal["musical", "jornalismo", "esportivo", "variedades", "religioso", "comunitario"] = "musical"
    dose_noticia: Literal["nenhuma", "pitada", "equilibrada", "jornalistica"] = "jornalistica"

    # Ver Fase A/H do plano-assuntos.md (app.models.programa.Programa) -- publico_alvo opcional
    # alimenta o matcher/reserva do banco de assuntos (deriva um briefing observado quando vazio,
    # ver app.topics.reserva); densidade_assunto regula quao informado o comentario livre deve
    # ser, mesmo espirito de dose_noticia.
    publico_alvo: str = ""
    densidade_assunto: Literal["leve", "equilibrada", "informado"] = "leve"

    # Persona (F7, app.live.persona): None = sem persona. O PUT grava inteira, como os demais campos do programa.
    persona: Persona | None = None

    @field_validator("perfil_programacao")
    @classmethod
    def _formato_do_catalogo(cls, valor: str) -> str:
        if valor not in ids_aceitos():
            raise PydanticCustomError("formato_invalido", "Formato desconhecido ou ainda não disponível: {formato}.",
                                      {"formato": valor[:40]})
        return valor


class ProgramaResponse(ProgramaRequest):
    id: int
    radio_config_id: int
    # Leitura tolerante (F6, risco 2 da auditoria): ecoa o valor gravado mesmo fora do catálogo (versão mais nova
    # do backend, edição direta no banco). O validador da requisição é herdado pelo nome, então é sobrescrito aqui;
    # redeclarar só o campo não basta.
    perfil_programacao: str = "padrao"
    # Relogio da hora (F1). Fora de ProgramaRequest de proposito (D6): os PUTs atuais ecoam o
    # programa inteiro e nao podem apaga-lo; grava-se por PUT/DELETE /programas/{id}/relogio.
    relogio_hora: RelogioHora | None = None

    model_config = {"from_attributes": True}

    @field_validator("relogio_hora", mode="wrap")
    @classmethod
    def _relogio_tolerante(cls, valor, handler: ValidatorFunctionWrapHandler):
        """JSON invalido no banco aparece como null (com log), em vez de derrubar a leitura."""
        if valor is None:
            return None
        try:
            return handler(valor)
        except ValidationError as erro:
            logger.warning("relogio_hora_invalido_na_leitura erros=%s", mensagens_de_erro(erro))
            return None

    @field_validator("persona", mode="before")
    @classmethod
    def _persona_tolerante(cls, valor):
        """Persona inválida no banco aparece como null (com log), em vez de derrubar a leitura (F7)."""
        p = persona_ou_none(valor)
        return p.model_dump() if p is not None else None

    @field_validator("perfil_programacao")
    @classmethod
    def _formato_do_catalogo(cls, valor: str) -> str:
        return valor


class FormatoResponse(BaseModel):
    """Formato do catálogo para o painel (F6, §6.10), inclusive os ainda não implementados."""

    id: str
    nome: str
    promessa: str
    conteudo: str
    conducao: str
    unidade_principal: str
    roteiro_padrao: list[str]
    relogio_padrao: str | None
    ia_pode_adicionar_blocos: bool
    participacao: str
    temas_revisao: list[str]
    reorientacao_s: int | None
    aliases: list[str]
    implementado: bool
    requer: str


class PresetRelogioResponse(BaseModel):
    id: str
    nome: str
    descricao: str
    fonte: str
    nota: str = ""
    relogio: RelogioHora
    totais: TotaisRelogio


class RadialistaProgramaRequest(BaseModel):
    papel: str = "Apresentador principal"
    comportamento: str = ""
    papel_bancada: str | None = None  # F13: mediador | comentarista | contraponto (ou nulo)


class RadialistaProgramaResponse(BaseModel):
    radio_config_id: int
    nome_locutor: str
    voz_id: str | None
    papel: str
    comportamento: str
    e_dono: bool
    papel_bancada: str | None = None


class GerarConfiguracaoIARequest(BaseModel):
    descricao: str = ""


class ConfiguracaoIAResponse(BaseModel):
    radialista: RadialistaResponse
    programa: ProgramaResponse
    combinacao: dict | None = None
    # Preço já medido desta geração (texto do locutor, programa e vinhetas); áudio das
    # vinhetas é processado depois e aparece no extrato. None com a medição desligada.
    custo_geracao_brl: float | None = None


class ConfiguracaoIAPreviewResponse(BaseModel):
    """Proposta de radialista+programa gerada via IA, ainda NAO gravada (ver Fase 2 do plano de
    melhoria) -- pra criar de verdade, revise/ajuste e poste em /config/radialistas e depois
    /config/radialistas/{id}/programas com o payload final."""

    radialista: RadialistaRequest
    programa: ProgramaRequest
    campos_corrigidos: list[str] = Field(default_factory=list)
    avisos: list[str] = Field(default_factory=list)
    # Id do registro em GeracaoIA (ver Fase 10 do plano de melhoria) -- devolva no
    # POST /gerar-ia/commit (campo geracao_id) pra fechar o loop de aprendizado.
    geracao_id: int | None = None
    combinacao: dict | None = None
    custo_geracao_brl: float | None = None


class ProgramaIAPreviewResponse(BaseModel):
    programa: ProgramaRequest
    campos_corrigidos: list[str] = Field(default_factory=list)
    avisos: list[str] = Field(default_factory=list)
    geracao_id: int | None = None


_DEFAULTS_CAMPOS_OBRIGATORIOS = {
    "nome": "Programa sem nome",
    "tom": "neutro",
    "horario_inicio": "08:00:00",
    "horario_fim": "09:00:00",
    "nome_locutor": "Locutor sem nome",
}


def _construir_com_defaults(modelo_cls: type[BaseModel], dados: dict) -> tuple[BaseModel, list[str]]:
    """Tenta validar `dados` contra `modelo_cls`; pra cada campo que falhar, aplica um default
    seguro (campo obrigatorio) ou remove a chave (campo opcional, cai no default do proprio
    schema) e tenta de novo -- em vez de derrubar a proposta inteira por causa de UM campo
    quebrado (ver Fase 6 do plano: proposta parcial em vez de 502-em-qualquer-coisa). Devolve o
    modelo ja valido + a lista dos campos que precisaram de correcao, pra marcar na revisao."""
    dados = dict(dados)
    corrigidos: list[str] = []
    while True:
        try:
            return modelo_cls(**dados), corrigidos
        except ValidationError as exc:
            algum_novo = False
            for erro in exc.errors():
                campo = str(erro["loc"][0]) if erro["loc"] else None
                if not campo or campo in corrigidos:
                    continue
                if campo in _DEFAULTS_CAMPOS_OBRIGATORIOS:
                    dados[campo] = _DEFAULTS_CAMPOS_OBRIGATORIOS[campo]
                else:
                    dados.pop(campo, None)
                corrigidos.append(campo)
                algum_novo = True
            if not algum_novo:
                raise


def _resumo_horario(programa: Programa) -> dict:
    """Horario + dias de um programa, resumidos pro contexto de geracao via IA -- sem isso a
    IA nao tem como propor um horario que nao colida com o que ja existe (ver
    _validar_conflito_horario), e a geracao acaba caindo em 409 na primeira tentativa quando o
    horario "obvio" pro pedido do usuario ja esta ocupado."""
    return {
        "horario_inicio": programa.horario_inicio.strftime("%H:%M"),
        "horario_fim": programa.horario_fim.strftime("%H:%M"),
        "dias_semana": programa.dias_semana or [],
    }


def _montar_roster_existente(db: Session, account: Account) -> list[dict]:
    """Radialistas + programas ja cadastrados na conta, resumidos pra dar contexto ao gerador
    de IA e evitar que ele crie algo quase identico ao que ja existe (ver app.llm.config_generator)."""
    linhas = (
        db.query(RadioConfig, Programa)
        .outerjoin(Programa, Programa.radio_config_id == RadioConfig.id)
        .filter(RadioConfig.account_id == account.id)
        .all()
    )
    roster: dict[int, dict] = {}
    for radialista, programa in linhas:
        entrada = roster.setdefault(
            radialista.id,
            {
                "nome_locutor": radialista.nome_locutor,
                "personalidade": radialista.personalidade,
                "voz_id": radialista.voz_id,
                "programas": [],
            },
        )
        if programa is not None:
            entrada["programas"].append({"nome": programa.nome, "tom": programa.tom, **_resumo_horario(programa)})
    return list(roster.values())


def _montar_programas_existentes(db: Session, account: Account, radialista: RadioConfig) -> list[dict]:
    """Todos os programas da CONTA (desse radialista e dos outros), resumidos pra dar contexto
    ao gerador de programa avulso via IA. Nome/genero repetido so importa pros programas do
    MESMO radialista, mas conflito de horario vale pra conta inteira -- so um programa toca por
    vez na frequencia, entao _validar_conflito_horario rejeita sobreposicao mesmo entre
    radialistas diferentes (ver app.llm.config_generator)."""
    linhas = (
        db.query(Programa, RadioConfig)
        .join(RadioConfig, Programa.radio_config_id == RadioConfig.id)
        .filter(RadioConfig.account_id == account.id)
        .all()
    )
    return [
        {
            "nome": p.nome,
            "tom": p.tom,
            "generos_musicais": p.generos_musicais,
            "mesmo_radialista": rc.id == radialista.id,
            **_resumo_horario(p),
        }
        for p, rc in linhas
    ]


def _buscar_radialista(db: Session, account: Account, radialista_id: int) -> RadioConfig:
    radialista = db.query(RadioConfig).filter_by(id=radialista_id, account_id=account.id).first()
    if radialista is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Radialista nao encontrado")
    return radialista


def _buscar_programa(db: Session, account: Account, programa_id: int) -> Programa:
    programa = (
        db.query(Programa)
        .join(RadioConfig, Programa.radio_config_id == RadioConfig.id)
        .filter(Programa.id == programa_id, RadioConfig.account_id == account.id)
        .first()
    )
    if programa is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Programa nao encontrado")
    from app.billing.contexto_ia import selecionar_programa
    selecionar_programa(programa)
    return programa


def _ocorrencias_conflitam(a, b) -> bool:
    # a e b tem .dias_semana e .data_especifica (ProgramaRequest ou Programa).
    data_a = a.data_especifica
    data_b = b.data_especifica

    if data_a is not None and data_b is not None:
        return data_a == data_b
    if data_a is not None:
        return not b.dias_semana or data_a.weekday() in b.dias_semana
    if data_b is not None:
        return not a.dias_semana or data_b.weekday() in a.dias_semana

    # Ambos recorrentes. Lista vazia = todos os dias, entao sempre conflita com qualquer outra lista.
    if not a.dias_semana or not b.dias_semana:
        return True
    return bool(set(a.dias_semana) & set(b.dias_semana))


def _horarios_conflitam(inicio_a, fim_a, inicio_b, fim_b) -> bool:
    return inicio_a < fim_b and inicio_b < fim_a


def _conflitos_horario(
    db: Session,
    account_id: int,
    dados: "ProgramaRequest",
    programa_id: int | None = None,
) -> list[tuple[Programa, RadioConfig]]:
    """Lista (sem levantar excecao) os programas da conta que colidem em horario com `dados` --
    usado tanto por _validar_conflito_horario (que levanta 409 no primeiro) quanto pelos avisos
    de coerencia da tela de preview (ver Fase 5 do plano de melhoria), onde conflito e' reportado
    pro usuario decidir, nao motivo pra falhar a geracao inteira."""
    query = (
        db.query(Programa, RadioConfig)
        .join(RadioConfig, Programa.radio_config_id == RadioConfig.id)
        .filter(RadioConfig.account_id == account_id)
    )
    if programa_id is not None:
        query = query.filter(Programa.id != programa_id)
    return [
        (outro, radialista_outro)
        for outro, radialista_outro in query.all()
        if _ocorrencias_conflitam(dados, outro)
        and _horarios_conflitam(dados.horario_inicio, dados.horario_fim, outro.horario_inicio, outro.horario_fim)
    ]


def _validar_conflito_horario(
    db: Session,
    account_id: int,
    dados: "ProgramaRequest",
    programa_id: int | None = None,
) -> None:
    """So um radialista fica no ar por vez no WhatsApp da conta (app/whatsapp/webhook.py::
    _radialista_no_ar escolhe so um, mesmo se varios radialistas tiverem programa ativo no
    mesmo horario). Por isso o conflito e checado contra TODOS os programas da conta,
    nao so os do mesmo radialista.
    """
    conflitos = _conflitos_horario(db, account_id, dados, programa_id)
    if conflitos:
        outro, radialista_outro = conflitos[0]
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Horario conflita com o programa '{outro.nome}' de {radialista_outro.nome_locutor} "
                f"({outro.horario_inicio}-{outro.horario_fim})"
            ),
        )


_BLOCOS_MUSICA = {"musica"}
_BLOCOS_NOTICIA = {"noticia", "escalada", "giro", "servico", "plantao", "reporter"}


def _registrar_geracao(
    db: Session, account: Account, tipo: str, descricao: str, contexto_usado: dict, proposta: dict
) -> int:
    """Loop de aprendizado (ver Fase 10 do plano de melhoria): registra toda geracao/refinamento
    via IA -- o que foi proposto (e' comparado depois, se o cliente commitar, com o que ele de
    fato editou/aceitou em _marcar_geracao_aceita) pra apontar que campos a IA erra
    sistematicamente, e alimentar os exemplos de prompt (ver app.llm.exemplos_config) com
    configuracoes reais em vez de exemplos escritos a mao."""
    registro = GeracaoIA(
        account_id=account.id,
        tipo=tipo,
        descricao=descricao,
        contexto_usado=contexto_usado,
        proposta=proposta,
    )
    db.add(registro)
    db.commit()
    db.refresh(registro)
    return registro.id


def _marcar_geracao_aceita(db: Session, account: Account, geracao_id: int | None, proposta_final: dict) -> None:
    """Marca uma geracao (ver _registrar_geracao) como aceita/commitada, com o payload final que
    o cliente de fato confirmou -- no-op se geracao_id nao foi informado (fluxo antigo/direto)
    ou nao pertence a essa conta."""
    if geracao_id is None:
        return
    registro = db.query(GeracaoIA).filter_by(id=geracao_id, account_id=account.id).first()
    if registro is None:
        return
    registro.aceita = True
    registro.proposta_final = proposta_final
    db.commit()


def _avisos_coerencia(
    db: Session,
    account: Account,
    programa_dados: "ProgramaRequest",
    radialista_dados: "RadialistaRequest | None" = None,
    roster_existente: list[dict] | None = None,
) -> list[str]:
    """Avisos NAO bloqueantes sobre a proposta gerada via IA, pra destacar na tela de revisao
    do preview (ver Fase 5 do plano de melhoria). Ao contrario da sanitizacao/defaults (Fase 6),
    aqui o dado nao esta errado o bastante pra corrigir sozinho -- so' merece uma segunda olhada
    do cliente antes de confirmar."""
    avisos: list[str] = []

    for outro, radialista_outro in _conflitos_horario(db, account.id, programa_dados):
        avisos.append(
            f"Horário conflita com '{outro.nome}' de {radialista_outro.nome_locutor} "
            f"({outro.horario_inicio}-{outro.horario_fim})."
        )

    blocos = {b.strip().lower() for b in programa_dados.estrutura_blocos}
    if programa_dados.generos_musicais and not (blocos & _BLOCOS_MUSICA):
        avisos.append("Tem gêneros musicais definidos mas nenhum bloco de música na estrutura.")
    if programa_dados.tipos_noticias and not (blocos & _BLOCOS_NOTICIA):
        avisos.append(
            "Tem tipos de notícia definidos mas nenhum bloco de notícia/escalada/giro/serviço/"
            "plantão na estrutura."
        )

    if radialista_dados is not None and radialista_dados.voz_id:
        for radialista in roster_existente or []:
            if radialista.get("voz_id") == radialista_dados.voz_id:
                avisos.append(f"A voz escolhida já é usada por '{radialista.get('nome_locutor')}' nessa conta.")
                break

    return avisos


def _validar_limite_agentes(db: Session, account: Account) -> None:
    limite = limite_agentes_efetivo(account)
    total_atual = db.query(RadioConfig).filter_by(account_id=account.id).count()
    if total_atual >= limite:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"Limite técnico: no máximo {limite} agente(s). "
                "Entre em contato para avaliar a capacidade da conta."
            ),
        )


def _validar_limite_radialistas_programa(db: Session, account: Account, programa: Programa) -> None:
    limite = limite_radialistas_por_programa(account)
    total_atual = 1 + (  # 1 = o dono, sempre conta
        db.query(ProgramaRadialista)
        .filter(
            ProgramaRadialista.programa_id == programa.id,
            ProgramaRadialista.radio_config_id != programa.radio_config_id,
        )
        .count()
    )
    if total_atual >= limite:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"Limite técnico: no máximo {limite} radialista(s) por programa. "
                "Entre em contato para avaliar a capacidade do programa."
            ),
        )


def _resposta_vinculo_radialista(
    radialista: RadioConfig, vinculo: ProgramaRadialista | None, e_dono: bool
) -> RadialistaProgramaResponse:
    return RadialistaProgramaResponse(
        radio_config_id=radialista.id,
        nome_locutor=radialista.nome_locutor,
        voz_id=radialista.voz_id,
        papel=vinculo.papel if vinculo else "Apresentador principal",
        comportamento=vinculo.comportamento if vinculo else "",
        e_dono=e_dono,
        papel_bancada=vinculo.papel_bancada if vinculo else None,
    )


_CHAVE_LIMITE_GERACAO = "gerar_config_ia"
_LIMITE_GERACAO_IA = 5
_JANELA_LIMITE_GERACAO_IA = 3600


def _validar_limite_geracao_ia(account: Account) -> None:
    """So VERIFICA o limite, sem consumir cota -- chame antes de tentar a geracao. Cota so' e'
    de fato consumida em _registrar_geracao_ia, depois que o LLM responde com sucesso (ver Fase
    2/6 do plano de melhoria: uma tentativa que falha no LLM nao pode queimar cota do cliente)."""
    if limite_atingido(
        f"{_CHAVE_LIMITE_GERACAO}:{account.id}", limite=_LIMITE_GERACAO_IA, janela_segundos=_JANELA_LIMITE_GERACAO_IA
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Limite de geracoes por IA atingido. Tenta de novo daqui a pouco.",
        )


def _registrar_geracao_ia(account: Account) -> None:
    """Consome uma unidade da cota de geracao via IA -- chame so depois que o LLM respondeu
    com sucesso (ver _validar_limite_geracao_ia)."""
    registrar_consumo(f"{_CHAVE_LIMITE_GERACAO}:{account.id}", janela_segundos=_JANELA_LIMITE_GERACAO_IA)


@router.get("/tipos-radio", response_model=list[TipoRadioResponse])
def listar_tipos_radio():
    return TIPOS_RADIO


@router.get("/radio", response_model=RadioContaResponse)
def obter_radio(account: Account = Depends(get_current_account)):
    return account


@router.put("/radio", response_model=RadioContaResponse)
def atualizar_radio(
    dados: RadioContaRequest,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    if dados.tipo_radio and not tipo_radio_valido(dados.tipo_radio):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tipo de radio invalido")
    for campo, valor in dados.model_dump().items():
        setattr(account, campo, valor)
    db.commit()
    db.refresh(account)
    return account


def _textos_para_sugestao(db: Session, account: Account) -> list[str]:
    """Textos que a rádio já tem e o TTS vai ler: identidade, lugar, patrocinadores, locutores e músicas."""
    from app.models.patrocinador import Patrocinador

    local = account.conhecimento_local or {}
    textos = [account.nome_radio or "", account.slogan or "", account.cidade or ""]
    for chave in ("bairros", "pontos_referencia", "eventos_recorrentes"):
        textos += [str(item) for item in (local.get(chave) or [])]
    textos += [p.nome for p in db.query(Patrocinador).filter_by(account_id=account.id)]
    radialistas = db.query(RadioConfig).filter_by(account_id=account.id).all()
    textos += [r.nome_locutor or "" for r in radialistas]
    programas = db.query(Programa).filter(Programa.radio_config_id.in_([r.id for r in radialistas])).all() \
        if radialistas else []
    for programa in programas:
        textos += list(programa.musicas_permitidas or [])
    if programas:
        musicas = (
            db.query(MusicaHistorico.canal, MusicaHistorico.titulo)
            .filter(MusicaHistorico.programa_id.in_([p.id for p in programas]))
            .order_by(MusicaHistorico.criado_em.desc())
            .limit(200)
            .all()
        )
        textos += [texto for linha in musicas for texto in linha]
    return textos


@router.get("/radio/glossario/sugestoes")
def sugerir_glossario(account: Account = Depends(get_current_account), db: Session = Depends(get_db)):
    """F9: termos que o TTS tende a errar (siglas, nomes com w/y/k/ph) nos textos da própria rádio, sem os que já
    estão no glossário. Heurística: quem decide a pronúncia é quem cadastra."""
    from app.tts.glossario import sugerir_termos

    termos = sugerir_termos(_textos_para_sugestao(db, account), (account.glossario_pronuncia or {}).keys())
    return {"termos": termos}


@router.get("/radialistas", response_model=list[RadialistaResponse])
def listar_radialistas(account: Account = Depends(get_current_account), db: Session = Depends(get_db)):
    return db.query(RadioConfig).filter_by(account_id=account.id).order_by(RadioConfig.id.asc()).all()


@router.post("/radialistas", response_model=RadialistaResponse, status_code=status.HTTP_201_CREATED)
def criar_radialista(
    dados: RadialistaRequest,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    validar_voz_ou_400(db, account, dados.voz_id)
    _validar_limite_agentes(db, account)
    radialista = RadioConfig(account_id=account.id, **dados.model_dump())
    db.add(radialista)
    db.commit()
    db.refresh(radialista)
    logger.info("Radialista criado: id=%s account_id=%s", radialista.id, account.id)
    return radialista


def _plano_atual(db: Session) -> dict | None:
    from app.billing.combinacoes import plano_ativo
    return plano_ativo(db)


def _custo_geracao(db: Session, account: Account) -> float | None:
    from app.billing.combinacoes import preco_operacao_brl
    from app.billing.contexto_ia import atual
    conta = atual.get()
    return preco_operacao_brl(db, account.id, conta.operacao) if conta else None


@router.post(
    "/radialistas/gerar-ia",
    response_model=ConfiguracaoIAResponse,
    status_code=status.HTTP_201_CREATED,
)
def gerar_radialista_ia(
    dados: GerarConfiguracaoIARequest,
    background_tasks: BackgroundTasks,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Gera e cria um radialista + programa completos a partir do tipo de radio da conta
    e/ou de uma descricao livre, via LLM.

    Excecao: se a conta tem exatamente um radialista e ele ainda nao foi configurado (sem
    voz definida -- e' o placeholder criado automaticamente no cadastro), a geracao PREENCHE
    esse radialista e seu programa em vez de criar um novo. Sem isso, toda conta nova no plano
    de entrada (1 agente) bateria o limite de agentes na primeira geracao, ja' que o placeholder
    do cadastro conta como o unico agente disponivel."""
    if not account.tipo_radio and not dados.descricao.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Escolha um tipo de radio ou descreva o programa",
        )

    # falha rapido, sem gastar LLM nem cota de geracao, se o plano ja esta no limite de agentes
    # e a conta nao tem placeholder pra reaproveitar (_commitar_radialista_gerado confere de
    # novo depois -- essa checagem aqui e' so' pra nao desperdicar a chamada).
    radialistas_da_conta = db.query(RadioConfig).filter_by(account_id=account.id).all()
    tem_placeholder = len(radialistas_da_conta) == 1 and radialistas_da_conta[0].voz_id is None
    if not tem_placeholder:
        _validar_limite_agentes(db, account)
    _validar_limite_geracao_ia(account)
    combinacao = _plano_atual(db)

    # roster inclui o proprio placeholder quando ele existe, mas _linha_roster_existente (no
    # gerador) ja descarta entradas sem personalidade e sem programas, entao ele nao polui o
    # contexto -- so os radialistas/programas ja configurados de verdade entram no prompt.
    roster_existente = _montar_roster_existente(db, account)

    try:
        dados_radialista, dados_programa = gerar_configuracao_ia(
            dados.descricao, account.tipo_radio, account, roster_existente
        )
    except ValueError:
        logger.exception("Falha ao gerar radialista+programa via IA: account_id=%s", account.id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Nao foi possivel gerar a configuracao agora. Tenta de novo em instantes.",
        )
    _registrar_geracao_ia(account)  # LLM respondeu -- so agora a tentativa consome cota

    try:
        radialista_dados = RadialistaRequest(**dados_radialista)
        programa_dados = ProgramaRequest(**dados_programa)
    except ValidationError as exc:
        try:
            dados_radialista, dados_programa = reparar_configuracao_ia(
                account.tipo_radio, account, roster_existente, dados_radialista, dados_programa, exc.errors()
            )
            radialista_dados = RadialistaRequest(**dados_radialista)
            programa_dados = ProgramaRequest(**dados_programa)
        except (ValueError, ValidationError):
            logger.exception("Reparo de radialista+programa tambem falhou: account_id=%s", account.id)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Nao foi possivel gerar a configuracao agora. Tenta de novo em instantes.",
            )

    programa_dados = preencher_fontes_programa(programa_dados, account)
    resposta = _commitar_radialista_gerado(
        db, account, radialista_dados, programa_dados, background_tasks, combinacao=combinacao
    )
    resposta.custo_geracao_brl = _custo_geracao(db, account)
    return resposta


def _commitar_radialista_gerado(
    db: Session,
    account: Account,
    radialista_dados: "RadialistaRequest",
    programa_dados: "ProgramaRequest",
    background_tasks: BackgroundTasks | None = None,
    combinacao: dict | None = None,
) -> "ConfiguracaoIAResponse":
    """Grava radialista+programa (ja validados) no banco -- usado tanto pelo endpoint atomico
    gerar_radialista_ia (gera e grava numa tacada so) quanto por commitar_radialista_ia_gerado
    (grava a proposta que o cliente revisou/ajustou na tela de preview, ver Fase 2 do plano).

    Excecao: se a conta tem exatamente um radialista sem voz definida (placeholder do
    cadastro), PREENCHE esse radialista/programa em vez de criar um novo -- sem isso toda conta
    nova (1 agente) bateria o limite de agentes nessa primeira geracao."""
    validar_voz_ou_400(db, account, radialista_dados.voz_id)

    radialistas_da_conta = db.query(RadioConfig).filter_by(account_id=account.id).all()
    radialista_placeholder = (
        radialistas_da_conta[0]
        if len(radialistas_da_conta) == 1 and radialistas_da_conta[0].voz_id is None
        else None
    )
    if radialista_placeholder is None:
        _validar_limite_agentes(db, account)

    if radialista_placeholder is not None:
        radialista = radialista_placeholder
        for campo, valor in radialista_dados.model_dump().items():
            setattr(radialista, campo, valor)
        db.flush()

        programa_existente = (
            db.query(Programa).filter_by(radio_config_id=radialista.id).order_by(Programa.id).first()
        )
        _validar_conflito_horario(
            db, account.id, programa_dados, programa_id=programa_existente.id if programa_existente else None
        )
        if programa_existente is not None:
            for campo, valor in programa_dados.model_dump().items():
                setattr(programa_existente, campo, valor)
            programa = programa_existente
        else:
            programa = Programa(radio_config_id=radialista.id, **programa_dados.model_dump())
            db.add(programa)
    else:
        radialista = RadioConfig(account_id=account.id, **radialista_dados.model_dump())
        db.add(radialista)
        db.flush()

        _validar_conflito_horario(db, account.id, programa_dados)
        programa = Programa(radio_config_id=radialista.id, **programa_dados.model_dump())
        db.add(programa)

    db.commit()
    db.refresh(radialista)
    db.refresh(programa)
    # Placeholder reaproveitado teve o programa sobrescrito -- vinhetas antigas (se houver) ficaram
    # com nome/texto do programa anterior, entao regera.
    criar_vinhetas_com_seguranca(
        db, account, radialista, programa, background_tasks, substituir=radialista_placeholder is not None
    )

    logger.info(
        "Radialista+programa gravados: radialista_id=%s programa_id=%s account_id=%s reaproveitado=%s",
        radialista.id,
        programa.id,
        account.id,
        radialista_placeholder is not None,
    )
    return ConfiguracaoIAResponse(radialista=radialista, programa=programa, combinacao=combinacao)


@router.post("/radialistas/gerar-ia/preview", response_model=ConfiguracaoIAPreviewResponse)
def gerar_radialista_ia_preview(
    dados: GerarConfiguracaoIARequest,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Gera radialista+programa via IA SEM gravar nada no banco e SEM consumir slot de agente
    do plano (ver Fase 2 do plano de melhoria) -- so depois de revisar/ajustar a proposta e'
    que o cliente commita via POST /config/radialistas + POST .../{id}/programas. Uma geracao
    ruim aqui nao vira lixo no banco nem queima o slot pago de agente.

    Campo com erro de validacao vira default marcado em campos_corrigidos em vez de derrubar a
    proposta inteira (ver Fase 6) -- so' depois de uma tentativa de reparo via LLM falhar."""
    if not account.tipo_radio and not dados.descricao.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Escolha um tipo de radio ou descreva o programa",
        )

    _validar_limite_geracao_ia(account)
    combinacao = _plano_atual(db)
    roster_existente = _montar_roster_existente(db, account)

    try:
        dados_radialista, dados_programa = gerar_configuracao_ia(
            dados.descricao, account.tipo_radio, account, roster_existente
        )
    except ValueError:
        logger.exception("Falha ao gerar preview de radialista+programa via IA: account_id=%s", account.id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Nao foi possivel gerar a configuracao agora. Tenta de novo em instantes.",
        )
    _registrar_geracao_ia(account)

    try:
        radialista_dados = RadialistaRequest(**dados_radialista)
        programa_dados = ProgramaRequest(**dados_programa)
        campos_corrigidos: list[str] = []
    except ValidationError as exc:
        try:
            dados_radialista, dados_programa = reparar_configuracao_ia(
                account.tipo_radio, account, roster_existente, dados_radialista, dados_programa, exc.errors()
            )
        except ValueError:
            logger.warning("Reparo de preview radialista+programa falhou -- caindo pra defaults", exc_info=True)
        radialista_dados, corrigidos_r = _construir_com_defaults(RadialistaRequest, dados_radialista)
        programa_dados, corrigidos_p = _construir_com_defaults(ProgramaRequest, dados_programa)
        campos_corrigidos = corrigidos_r + corrigidos_p

    programa_dados = preencher_fontes_programa(programa_dados, account)
    avisos = _avisos_coerencia(db, account, programa_dados, radialista_dados, roster_existente)
    geracao_id = _registrar_geracao(
        db,
        account,
        "radialista",
        dados.descricao,
        {"tipo_radio": account.tipo_radio, "qtd_radialistas_existentes": len(roster_existente)},
        {
            "radialista": radialista_dados.model_dump(mode="json"),
            "programa": programa_dados.model_dump(mode="json"),
        },
    )
    return ConfiguracaoIAPreviewResponse(
        radialista=radialista_dados,
        programa=programa_dados,
        campos_corrigidos=campos_corrigidos,
        avisos=avisos,
        geracao_id=geracao_id,
        combinacao=combinacao,
        custo_geracao_brl=_custo_geracao(db, account),
    )


class ConfiguracaoIACommitRequest(BaseModel):
    radialista: RadialistaRequest
    programa: ProgramaRequest
    # Id devolvido pelo preview (ver ConfiguracaoIAPreviewResponse.geracao_id) -- opcional, fecha
    # o loop de aprendizado (Fase 10) marcando a geracao como aceita com o payload final.
    geracao_id: int | None = None


@router.post(
    "/radialistas/gerar-ia/commit",
    response_model=ConfiguracaoIAResponse,
    status_code=status.HTTP_201_CREATED,
)
def commitar_radialista_ia(
    dados: ConfiguracaoIACommitRequest,
    background_tasks: BackgroundTasks,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Grava o radialista+programa que o cliente revisou/ajustou depois de um POST em
    /radialistas/gerar-ia/preview (ver Fase 2 do plano de melhoria) -- sem chamar o LLM de novo,
    so aplica a mesma logica de reaproveitamento de placeholder e limite de agentes do endpoint
    atomico gerar_radialista_ia."""
    combinacao = _plano_atual(db)
    resultado = _commitar_radialista_gerado(
        db, account, dados.radialista, dados.programa, background_tasks, combinacao=combinacao
    )
    _marcar_geracao_aceita(
        db,
        account,
        dados.geracao_id,
        {
            "radialista": resultado.radialista.model_dump(mode="json"),
            "programa": resultado.programa.model_dump(mode="json"),
        },
    )
    return resultado


class RefinarConfiguracaoIARequest(BaseModel):
    """Corpo do refinamento parcial da tela de revisao (ver Fase 7 do plano de melhoria):
    escopo='persona' regenera so' nome/personalidade/voz mantendo o programa; escopo='programa'
    regenera so' o programa mantendo a persona; escopo='ajuste' aplica `instrucao` (texto livre)
    em cima do par atual. `radialista`/`programa` sao sempre o estado ATUAL da tela de revisao
    (ja pode ter sido editado a mao), nunca a proposta original."""

    descricao: str = ""
    escopo: Literal["persona", "programa", "ajuste"]
    instrucao: str = ""
    radialista: RadialistaRequest
    programa: ProgramaRequest


@router.post("/radialistas/gerar-ia/refinar", response_model=ConfiguracaoIAPreviewResponse)
def refinar_radialista_ia_preview(
    dados: RefinarConfiguracaoIARequest,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Refinamento parcial da proposta ainda em revisao (ver Fase 7) -- mais barato e preciso
    que "gerar tudo de novo": troca so' a persona, so' o programa, ou aplica um ajuste em texto
    livre sobre o que ja esta na tela. Nada e' gravado aqui (mesma garantia do preview)."""
    _validar_limite_geracao_ia(account)
    combinacao = _plano_atual(db)
    roster_existente = _montar_roster_existente(db, account)

    try:
        if dados.escopo == "persona":
            dados_radialista = gerar_persona_ia(dados.descricao, account.tipo_radio, account, roster_existente)
            dados_programa = dados.programa.model_dump(mode="json")
        elif dados.escopo == "programa":
            programas_existentes = programas_existentes_do_roster(roster_existente)
            dados_radialista = dados.radialista.model_dump(mode="json")
            dados_programa = gerar_programa_ia(
                dados.descricao,
                dados.radialista.nome_locutor,
                dados.radialista.personalidade,
                account.tipo_radio,
                account,
                dados.radialista.voz_id,
                programas_existentes,
            )
        else:
            dados_radialista, dados_programa = ajustar_configuracao_ia(
                dados.instrucao,
                dados.radialista.model_dump(mode="json"),
                dados.programa.model_dump(mode="json"),
                account.tipo_radio,
                account,
            )
    except ValueError:
        logger.exception("Falha ao refinar radialista+programa via IA: account_id=%s escopo=%s", account.id, dados.escopo)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Nao foi possivel gerar a configuracao agora. Tenta de novo em instantes.",
        )
    _registrar_geracao_ia(account)

    try:
        radialista_dados = RadialistaRequest(**dados_radialista)
        programa_dados = ProgramaRequest(**dados_programa)
        campos_corrigidos: list[str] = []
    except ValidationError as exc:
        try:
            dados_radialista, dados_programa = reparar_configuracao_ia(
                account.tipo_radio, account, roster_existente, dados_radialista, dados_programa, exc.errors()
            )
            radialista_dados = RadialistaRequest(**dados_radialista)
            programa_dados = ProgramaRequest(**dados_programa)
        except (ValueError, ValidationError):
            logger.warning("Reparo de refinamento falhou -- caindo pra defaults", exc_info=True)
        radialista_dados, corrigidos_r = _construir_com_defaults(RadialistaRequest, dados_radialista)
        programa_dados, corrigidos_p = _construir_com_defaults(ProgramaRequest, dados_programa)
        campos_corrigidos = corrigidos_r + corrigidos_p

    if dados.escopo == "programa":
        programa_dados = preencher_fontes_programa(programa_dados, account)
    avisos = _avisos_coerencia(db, account, programa_dados, radialista_dados, roster_existente)
    geracao_id = _registrar_geracao(
        db,
        account,
        "refinamento",
        dados.instrucao or dados.descricao,
        {"escopo": dados.escopo},
        {
            "radialista": radialista_dados.model_dump(mode="json"),
            "programa": programa_dados.model_dump(mode="json"),
        },
    )
    return ConfiguracaoIAPreviewResponse(
        radialista=radialista_dados,
        programa=programa_dados,
        campos_corrigidos=campos_corrigidos,
        avisos=avisos,
        geracao_id=geracao_id,
        combinacao=combinacao,
        custo_geracao_brl=_custo_geracao(db, account),
    )


@router.get("/radialistas/{radialista_id}", response_model=RadialistaResponse)
def obter_radialista(
    radialista_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    return _buscar_radialista(db, account, radialista_id)


@router.put("/radialistas/{radialista_id}", response_model=RadialistaResponse)
def atualizar_radialista(
    radialista_id: int,
    dados: RadialistaRequest,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    validar_voz_ou_400(db, account, dados.voz_id)
    radialista = _buscar_radialista(db, account, radialista_id)
    for campo, valor in dados.model_dump().items():
        setattr(radialista, campo, valor)
    db.commit()
    db.refresh(radialista)
    return radialista


@router.delete("/radialistas/{radialista_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_radialista(
    radialista_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    radialista = _buscar_radialista(db, account, radialista_id)
    programas_do_radialista = [p.id for p in db.query(Programa.id).filter_by(radio_config_id=radialista.id).all()]
    from app.models.canal_whatsapp import EntradaWhatsapp, EnvioWhatsapp
    if db.query(EntradaWhatsapp.id).filter_by(radio_config_id=radialista.id).first() or db.query(EnvioWhatsapp.id).join(
        InteractionLog, InteractionLog.id == EnvioWhatsapp.log_id,
    ).filter(InteractionLog.radio_config_id == radialista.id).first():
        raise HTTPException(409, "Desative este radialista para preservar o histórico de atendimento")
    # remove vinculos onde ele participa como co-apresentador em programas de outros
    # radialistas, e os vinculos dos programas dele que estao pra ser excluidos.
    db.query(ProgramaRadialista).filter_by(radio_config_id=radialista.id).delete()
    if programas_do_radialista:
        db.query(ProgramaRadialista).filter(ProgramaRadialista.programa_id.in_(programas_do_radialista)).delete(
            synchronize_session=False
        )
    from app.models.mensagem_ouvinte import MensagemOuvinte
    db.query(MensagemOuvinte).filter_by(radio_config_id=radialista.id).delete()
    db.query(InteractionLog).filter_by(radio_config_id=radialista.id).delete()
    db.query(FilaAoVivo).filter_by(radio_config_id=radialista.id).delete()
    # Promessas no ar (F4): FK sem cascata para programas e radio_configs.
    db.query(PromessaNoAr).filter_by(radio_config_id=radialista.id).delete()
    if programas_do_radialista:
        db.query(PromessaNoAr).filter(PromessaNoAr.programa_id.in_(programas_do_radialista)).delete(
            synchronize_session=False
        )
        db.query(MusicaHistorico).filter(MusicaHistorico.programa_id.in_(programas_do_radialista)).delete(
            synchronize_session=False
        )
        db.query(AsRunEvento).filter(AsRunEvento.programa_id.in_(programas_do_radialista)).delete(
            synchronize_session=False
        )
        db.query(FalaEmRevisao).filter(FalaEmRevisao.programa_id.in_(programas_do_radialista)).delete(
            synchronize_session=False
        )
        db.query(TemaHistorico).filter(TemaHistorico.programa_id.in_(programas_do_radialista)).delete(
            synchronize_session=False
        )
    for programa_id in programas_do_radialista:
        from app.live.gravacao import excluir_gravacoes_programa
        excluir_gravacoes_programa(db, account.id, programa_id)
        from app.whatsapp.arquivo import arquivar_programa
        arquivar_programa(db, programa_id)
        db.query(NoticiaHistorico).filter_by(programa_id=programa_id).delete()
        db.query(AssuntoPrograma).filter_by(programa_id=programa_id).delete()
        excluir_dados_do_programa(db, account.id, programa_id)
    db.query(Programa).filter_by(radio_config_id=radialista.id).delete()
    db.delete(radialista)
    db.commit()
    logger.info("Radialista excluido: id=%s account_id=%s", radialista_id, account.id)


@router.get("/programas", response_model=list[ProgramaResponse])
def listar_programas_da_conta(account: Account = Depends(get_current_account), db: Session = Depends(get_db)):
    """Todos os programas da conta (ex.: escolha de modelos por programa em /billing)."""
    return (
        db.query(Programa)
        .join(RadioConfig, Programa.radio_config_id == RadioConfig.id)
        .filter(RadioConfig.account_id == account.id)
        .order_by(Programa.horario_inicio.asc(), Programa.id.asc())
        .all()
    )


class InserirBlocosProgramasRequest(BaseModel):
    programa_ids: list[int] = Field(min_length=1)
    blocos: list[str] = Field(min_length=1)
    modo: ModoInsercao = "por_blocos"
    evitar_duplicados: bool = True
    dry_run: bool = False


class BlocoResumoEstrutura(BaseModel):
    tipo: str
    rotulo: str
    itens: list[str]
    vinhetas_count: int = 0


class InserirBlocosProgramaResultado(BaseModel):
    programa_id: int
    nome: str
    usa_relogio: bool = False
    adicionados: list[str]
    ignorados: list[str]
    estrutura_blocos: list[str]
    pool_adicionados: dict[str, list[int]] = Field(default_factory=dict)
    pool_totais: dict[str, int] = Field(default_factory=dict)
    blocos_resumo: list[BlocoResumoEstrutura] = Field(default_factory=list)
    avisos: list[str] = Field(default_factory=list)


class VinhetaPoolItemResponse(BaseModel):
    biblioteca_audio_id: int
    nome: str
    papel: str
    origem: str
    uso: str
    duracao_segundos: int | None
    ativo: bool
    tem_audio: bool
    no_pool_manual: bool
    ordem: int


def _validar_blocos_insercao(db: Session, account: Account, blocos: list[str]) -> list[str]:
    vinheta_ids: set[int] = set()
    patrocinador_ids: set[int] = set()
    limpos: list[str] = []

    for bloco in blocos:
        valor = bloco.strip()
        if valor.startswith("vinheta:") and valor[8:].isdigit():
            vinheta_ids.add(int(valor[8:]))
            limpos.append(valor)
        elif valor.startswith("patrocinador:") and valor[13:].isdigit():
            patrocinador_ids.add(int(valor[13:]))
            limpos.append(valor)
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Bloco invalido para insercao em lote: {bloco}",
            )

    if vinheta_ids:
        encontrados = {
            row[0]
            for row in db.query(BibliotecaAudioItem.id)
            .filter(BibliotecaAudioItem.account_id == account.id, BibliotecaAudioItem.id.in_(vinheta_ids))
            .all()
        }
        if encontrados != vinheta_ids:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item da biblioteca nao encontrado")

    if patrocinador_ids:
        encontrados = {
            row[0]
            for row in db.query(Patrocinador.id)
            .filter(Patrocinador.account_id == account.id, Patrocinador.id.in_(patrocinador_ids))
            .all()
        }
        if encontrados != patrocinador_ids:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patrocinador nao encontrado")

    return limpos


@router.post("/programas/inserir-blocos", response_model=list[InserirBlocosProgramaResultado])
def inserir_blocos_em_programas(
    dados: InserirBlocosProgramasRequest,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Insere vinhetas e/ou propagandas em um ou mais programas existentes da conta.

    No modo padrão ``por_blocos``, separa por papel editorial (máximo 1 vinheta por bloco),
    agrupa comerciais em breaks e vincula vinhetas ao pool de rotação do programa. Com
    ``dry_run=True``, calcula e devolve a prévia sem gravar no banco.
    """
    blocos_validos = _validar_blocos_insercao(db, account, dados.blocos)
    ids_unicos = list(dict.fromkeys(dados.programa_ids))

    programas = (
        db.query(Programa)
        .join(RadioConfig, Programa.radio_config_id == RadioConfig.id)
        .filter(RadioConfig.account_id == account.id, Programa.id.in_(ids_unicos))
        .all()
    )
    por_id = {p.id: p for p in programas}
    if len(por_id) != len(ids_unicos):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Programa nao encontrado")

    resultados: list[InserirBlocosProgramaResultado] = []
    for programa_id in ids_unicos:
        programa = por_id[programa_id]
        if dados.modo == "por_blocos":
            plano = (
                planejar_insercao_por_blocos(
                    db, account.id, programa, blocos_validos, evitar_duplicados=dados.evitar_duplicados
                )
                if dados.dry_run
                else aplicar_insercao_por_blocos(
                    db, account.id, programa, blocos_validos, evitar_duplicados=dados.evitar_duplicados
                )
            )
            resultados.append(
                InserirBlocosProgramaResultado(
                    programa_id=plano.programa_id,
                    nome=plano.nome,
                    usa_relogio=plano.usa_relogio,
                    adicionados=plano.adicionados,
                    ignorados=plano.ignorados,
                    estrutura_blocos=plano.estrutura_blocos,
                    pool_adicionados=plano.pool_adicionados,
                    pool_totais=plano.pool_totais,
                    blocos_resumo=[
                        BlocoResumoEstrutura(
                            tipo=seg.tipo,
                            rotulo=seg.rotulo,
                            itens=seg.itens,
                            vinhetas_count=seg.vinhetas_count,
                        )
                        for seg in plano.blocos_resumo
                    ],
                    avisos=plano.avisos,
                )
            )
        else:
            estrutura_original = list(programa.estrutura_blocos or [])
            estrutura, adicionados, ignorados = inserir_blocos_na_estrutura(
                programa,
                blocos_validos,
                modo=dados.modo,
                evitar_duplicados=dados.evitar_duplicados,
            )
            if dados.dry_run:
                programa.estrutura_blocos = estrutura_original
            politica = politica_do_programa(programa)
            resumo = segmentar_estrutura(estrutura, politica)
            resultados.append(
                InserirBlocosProgramaResultado(
                    programa_id=programa.id,
                    nome=programa.nome,
                    usa_relogio=programa.relogio_hora is not None,
                    adicionados=adicionados,
                    ignorados=ignorados,
                    estrutura_blocos=estrutura,
                    blocos_resumo=[
                        BlocoResumoEstrutura(
                            tipo=seg.tipo,
                            rotulo=seg.rotulo,
                            itens=seg.itens,
                            vinhetas_count=seg.vinhetas_count,
                        )
                        for seg in resumo
                    ],
                )
            )

    if dados.dry_run:
        db.rollback()
    else:
        db.commit()
        logger.info(
            "Blocos inseridos em lote nos programas: programas=%s blocos=%s modo=%s account_id=%s",
            ids_unicos,
            blocos_validos,
            dados.modo,
            account.id,
        )
    return resultados


def _buscar_programa_da_conta(db: Session, account: Account, programa_id: int) -> Programa:
    programa = (
        db.query(Programa)
        .join(RadioConfig, Programa.radio_config_id == RadioConfig.id)
        .filter(Programa.id == programa_id, RadioConfig.account_id == account.id)
        .first()
    )
    if programa is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Programa nao encontrado")
    return programa


@router.post("/programas/{programa_id}/reorganizar-blocos", response_model=InserirBlocosProgramaResultado)
def reorganizar_blocos_do_programa(
    programa_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Reorganiza um programa existente no padrão rádio comercial (máximo 1 vinheta por bloco,
    pool de rotação por papel e comerciais agrupados em breaks)."""
    programa = _buscar_programa_da_conta(db, account, programa_id)
    plano = reorganizar_estrutura_por_blocos(db, account.id, programa)
    db.commit()
    logger.info("Estrutura reorganizada por blocos: programa_id=%s account_id=%s", programa.id, account.id)
    return InserirBlocosProgramaResultado(
        programa_id=plano.programa_id,
        nome=plano.nome,
        usa_relogio=plano.usa_relogio,
        adicionados=plano.adicionados,
        ignorados=plano.ignorados,
        estrutura_blocos=plano.estrutura_blocos,
        pool_adicionados=plano.pool_adicionados,
        pool_totais=plano.pool_totais,
        blocos_resumo=[
            BlocoResumoEstrutura(
                tipo=seg.tipo,
                rotulo=seg.rotulo,
                itens=seg.itens,
                vinhetas_count=seg.vinhetas_count,
            )
            for seg in plano.blocos_resumo
        ],
        avisos=plano.avisos,
    )


@router.get("/programas/{programa_id}/vinhetas-pool", response_model=list[VinhetaPoolItemResponse])
def listar_vinhetas_pool_programa(
    programa_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Lista todas as vinhetas em rotação no programa (vínculos manuais + automáticas do programa)."""
    programa = _buscar_programa_da_conta(db, account, programa_id)
    categorias = {
        c.id: c.nome
        for c in db.query(CategoriaVinheta).filter_by(account_id=account.id, tipo="biblioteca").all()
    }
    vinculos = (
        db.query(ProgramaVinheta, BibliotecaAudioItem)
        .join(BibliotecaAudioItem, ProgramaVinheta.biblioteca_audio_id == BibliotecaAudioItem.id)
        .filter(ProgramaVinheta.programa_id == programa.id, BibliotecaAudioItem.account_id == account.id)
        .order_by(ProgramaVinheta.papel.asc(), ProgramaVinheta.ordem.asc(), ProgramaVinheta.id.asc())
        .all()
    )
    itens: list[VinhetaPoolItemResponse] = []
    vistos: set[tuple[int, str]] = set()
    for vinculo, item in vinculos:
        vistos.add((item.id, vinculo.papel))
        itens.append(
            VinhetaPoolItemResponse(
                biblioteca_audio_id=item.id,
                nome=item.nome,
                papel=vinculo.papel,
                origem=item.origem,
                uso=item.uso,
                duracao_segundos=item.duracao_segundos,
                ativo=item.ativo,
                tem_audio=bool(item.audio_path),
                no_pool_manual=True,
                ordem=vinculo.ordem,
            )
        )

    autos = (
        db.query(BibliotecaAudioItem)
        .filter_by(account_id=account.id, programa_id=programa.id, origem="auto")
        .order_by(BibliotecaAudioItem.id.asc())
        .all()
    )
    for item in autos:
        papel = papel_efetivo(item, categorias.get(item.categoria_id))
        if papel not in PAPEIS_POOL or (item.id, papel) in vistos:
            continue
        itens.append(
            VinhetaPoolItemResponse(
                biblioteca_audio_id=item.id,
                nome=item.nome,
                papel=papel,
                origem=item.origem,
                uso=item.uso,
                duracao_segundos=item.duracao_segundos,
                ativo=item.ativo,
                tem_audio=bool(item.audio_path),
                no_pool_manual=False,
                ordem=0,
            )
        )
    return itens


@router.delete(
    "/programas/{programa_id}/vinhetas-pool/{biblioteca_audio_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remover_vinheta_pool_programa(
    programa_id: int,
    biblioteca_audio_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Remove o vínculo de rotação de uma vinheta com o programa (sem apagar o áudio da biblioteca)."""
    programa = _buscar_programa_da_conta(db, account, programa_id)
    removidos = (
        db.query(ProgramaVinheta)
        .filter_by(programa_id=programa.id, biblioteca_audio_id=biblioteca_audio_id)
        .delete(synchronize_session=False)
    )
    if not removidos:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vinheta nao vinculada ao programa")
    db.commit()


@router.get("/radialistas/{radialista_id}/programas", response_model=list[ProgramaResponse])
def listar_programas(
    radialista_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    radialista = _buscar_radialista(db, account, radialista_id)
    return (
        db.query(Programa)
        .filter_by(radio_config_id=radialista.id)
        .order_by(Programa.horario_inicio.asc())
        .all()
    )


@router.post(
    "/radialistas/{radialista_id}/programas",
    response_model=ProgramaResponse,
    status_code=status.HTTP_201_CREATED,
)
def criar_programa(
    radialista_id: int,
    dados: ProgramaRequest,
    background_tasks: BackgroundTasks,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    radialista = _buscar_radialista(db, account, radialista_id)
    _validar_conflito_horario(db, account.id, dados)
    programa = Programa(radio_config_id=radialista.id, **dados.model_dump())
    db.add(programa)
    db.commit()
    db.refresh(programa)
    criar_vinhetas_com_seguranca(db, account, radialista, programa, background_tasks)
    logger.info("Programa criado: id=%s radialista_id=%s", programa.id, radialista.id)
    return programa


@router.post(
    "/radialistas/{radialista_id}/programas/gerar-ia",
    response_model=ProgramaResponse,
    status_code=status.HTTP_201_CREATED,
)
def gerar_programa_ia_endpoint(
    radialista_id: int,
    dados: GerarConfiguracaoIARequest,
    background_tasks: BackgroundTasks,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Gera e cria um programa completo pra um radialista ja existente, a partir do tipo de
    radio da conta e/ou de uma descricao livre, via LLM."""
    if not account.tipo_radio and not dados.descricao.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Escolha um tipo de radio ou descreva o programa",
        )
    radialista = _buscar_radialista(db, account, radialista_id)
    _validar_limite_geracao_ia(account)

    programas_existentes = _montar_programas_existentes(db, account, radialista)

    try:
        dados_programa = gerar_programa_ia(
            dados.descricao,
            radialista.nome_locutor,
            radialista.personalidade,
            account.tipo_radio,
            account,
            radialista.voz_id,
            programas_existentes,
        )
    except ValueError:
        logger.exception("Falha ao gerar programa via IA: radialista_id=%s", radialista_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Nao foi possivel gerar a configuracao agora. Tenta de novo em instantes.",
        )
    _registrar_geracao_ia(account)

    try:
        programa_dados = ProgramaRequest(**dados_programa)
    except ValidationError as exc:
        try:
            dados_programa = reparar_programa_ia(
                radialista.nome_locutor,
                radialista.personalidade,
                account.tipo_radio,
                account,
                radialista.voz_id,
                programas_existentes,
                dados_programa,
                exc.errors(),
            )
            programa_dados = ProgramaRequest(**dados_programa)
        except (ValueError, ValidationError):
            logger.exception("Reparo de programa via IA tambem falhou: radialista_id=%s", radialista_id)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Nao foi possivel gerar a configuracao agora. Tenta de novo em instantes.",
            )

    _validar_conflito_horario(db, account.id, programa_dados)
    programa_dados = preencher_fontes_programa(programa_dados, account)
    programa = Programa(radio_config_id=radialista.id, **programa_dados.model_dump())
    db.add(programa)
    db.commit()
    db.refresh(programa)
    criar_vinhetas_com_seguranca(db, account, radialista, programa, background_tasks)
    logger.info("Programa gerado via IA: id=%s radialista_id=%s", programa.id, radialista.id)
    return programa


@router.post(
    "/radialistas/{radialista_id}/programas/gerar-ia/preview",
    response_model=ProgramaIAPreviewResponse,
)
def gerar_programa_ia_preview(
    radialista_id: int,
    dados: GerarConfiguracaoIARequest,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Como gerar_radialista_ia_preview, mas pra um programa novo de um radialista ja existente
    -- gera SEM gravar, quem chama commita via POST /config/radialistas/{id}/programas depois
    de revisar (ver Fase 2 do plano de melhoria)."""
    if not account.tipo_radio and not dados.descricao.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Escolha um tipo de radio ou descreva o programa",
        )
    radialista = _buscar_radialista(db, account, radialista_id)
    _validar_limite_geracao_ia(account)

    programas_existentes = _montar_programas_existentes(db, account, radialista)

    try:
        dados_programa = gerar_programa_ia(
            dados.descricao,
            radialista.nome_locutor,
            radialista.personalidade,
            account.tipo_radio,
            account,
            radialista.voz_id,
            programas_existentes,
        )
    except ValueError:
        logger.exception("Falha ao gerar preview de programa via IA: radialista_id=%s", radialista_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Nao foi possivel gerar a configuracao agora. Tenta de novo em instantes.",
        )
    _registrar_geracao_ia(account)

    try:
        programa_dados = ProgramaRequest(**dados_programa)
        campos_corrigidos: list[str] = []
    except ValidationError as exc:
        try:
            dados_programa = reparar_programa_ia(
                radialista.nome_locutor,
                radialista.personalidade,
                account.tipo_radio,
                account,
                radialista.voz_id,
                programas_existentes,
                dados_programa,
                exc.errors(),
            )
        except ValueError:
            logger.warning("Reparo de preview de programa falhou -- caindo pra defaults", exc_info=True)
        programa_dados, campos_corrigidos = _construir_com_defaults(ProgramaRequest, dados_programa)

    programa_dados = preencher_fontes_programa(programa_dados, account)
    avisos = _avisos_coerencia(db, account, programa_dados)
    geracao_id = _registrar_geracao(
        db,
        account,
        "programa",
        dados.descricao,
        {"tipo_radio": account.tipo_radio, "radialista_id": radialista_id},
        {"programa": programa_dados.model_dump(mode="json")},
    )
    return ProgramaIAPreviewResponse(
        programa=programa_dados, campos_corrigidos=campos_corrigidos, avisos=avisos, geracao_id=geracao_id
    )


class AjustarProgramaIARequest(BaseModel):
    instrucao: str
    programa: ProgramaRequest


@router.post("/programas/gerar-ia/ajustar", response_model=ProgramaIAPreviewResponse)
def ajustar_programa_ia_preview(
    dados: AjustarProgramaIARequest,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Aplica um ajuste em texto livre (ex.: "mais serio", "tira o bloco de noticia") sobre um
    programa que ja esta na tela (gerado por IA ou nao, novo ou ja existente -- ver Fase 7 do
    plano de melhoria). Nao grava nada; quem chama salva via POST/PUT normal depois."""
    if not dados.instrucao.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Descreva o ajuste que voce quer")

    _validar_limite_geracao_ia(account)
    try:
        dados_programa = ajustar_programa_ia(
            dados.instrucao, dados.programa.model_dump(mode="json"), account.tipo_radio, account
        )
    except ValueError:
        logger.exception("Falha ao ajustar programa via IA: account_id=%s", account.id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Nao foi possivel aplicar o ajuste agora. Tenta de novo em instantes.",
        )
    _registrar_geracao_ia(account)

    try:
        programa_dados = ProgramaRequest(**dados_programa)
        campos_corrigidos: list[str] = []
    except ValidationError:
        logger.warning("Ajuste de programa devolveu campo invalido -- caindo pra defaults", exc_info=True)
        programa_dados, campos_corrigidos = _construir_com_defaults(ProgramaRequest, dados_programa)

    avisos = _avisos_coerencia(db, account, programa_dados)
    geracao_id = _registrar_geracao(
        db,
        account,
        "refinamento",
        dados.instrucao,
        {"escopo": "ajuste"},
        {"programa": programa_dados.model_dump(mode="json")},
    )
    return ProgramaIAPreviewResponse(
        programa=programa_dados, campos_corrigidos=campos_corrigidos, avisos=avisos, geracao_id=geracao_id
    )


class DescobrirFontesRequest(PerfilFontes):
    atualizar: bool = False


@router.post("/programas/fontes/descobrir", response_model=DescobertaFontes)
def descobrir_fontes_programa(
    dados: DescobrirFontesRequest,
    account: Account = Depends(get_current_account),
):
    """Pesquisa contextual para o rascunho; só o salvamento do programa grava a seleção."""
    if not dados.nome.strip():
        raise HTTPException(status_code=400, detail="Informe o nome do programa para buscar fontes.")
    chave = f"descoberta-fontes:{account.id}"
    if limite_atingido(chave, limite=30, janela_segundos=3600):
        raise HTTPException(status_code=429, detail="Limite de buscas de fontes atingido. Tente mais tarde.")
    registrar_consumo(chave, janela_segundos=3600)
    perfil = PerfilFontes.model_validate(dados.model_dump(exclude={"atualizar"}))
    return descobrir_fontes(perfil, account, atualizar=dados.atualizar)


@router.get("/programas/{programa_id}", response_model=ProgramaResponse)
def obter_programa(
    programa_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    return _buscar_programa(db, account, programa_id)


@router.post("/programas/{programa_id}/relatorio")
def relatorio_pos_programa(
    programa_id: int,
    resumo: dict = Body(...),
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Relatório pós-programa (F11 item 2) a partir do resumo (mesmo formato do simulador). Função pura: não
    lê o as-run. Quando o as-run persistente (F11 item 1) existir, este endpoint passa a montar o resumo sozinho."""
    programa = _buscar_programa(db, account, programa_id)
    return {"programa_id": programa.id, **montar_relatorio(resumo)}


@router.get("/programas/{programa_id}/relatorio")
def relatorio_do_dia(
    programa_id: int,
    data: datetime.date | None = None,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Relatório pós-programa (F11 item 2) do dia `data` (padrão: hoje no fuso da rádio), montado do banco: as-run
    confirmado pelo player, promessas e pedidos do dia. `nao_medido`: seções que o banco não guarda."""
    from zoneinfo import ZoneInfo

    from app.live.resumo_programa import NAO_MEDIDO, resumo_do_dia

    programa = _buscar_programa(db, account, programa_id)
    radio_config = db.get(RadioConfig, programa.radio_config_id)
    timezone = (radio_config.timezone if radio_config else None) or "America/Sao_Paulo"
    dia = data or datetime.datetime.now(ZoneInfo(timezone)).date()
    resumo, as_run = resumo_do_dia(db, account.id, programa, programa.radio_config_id, dia, timezone)
    return {"programa_id": programa.id, "data": dia.isoformat(), "as_run": as_run, "nao_medido": list(NAO_MEDIDO),
            **montar_relatorio(resumo)}


def _falas_revisao_json(linhas) -> list[dict]:
    return [
        {"id": fala.id, "categoria": fala.categoria, "texto": fala.texto, "rota": fala.rota, "motivo": fala.motivo,
         "estado": fala.estado, "criado_em": fala.criado_em.isoformat(),
         "prazo_em": fala.prazo_em.isoformat() if fala.prazo_em else None}
        for fala in linhas
    ]


@router.get("/programas/{programa_id}/cortes")
def listar_cortes(
    programa_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Cortes que fazem sentido sozinhos, marcados a partir do as-run (F14 item 2)."""
    _buscar_programa(db, account, programa_id)
    linhas = (
        db.query(AsRunEvento)
        .filter_by(programa_id=programa_id, account_id=account.id)
        .order_by(AsRunEvento.ordem.asc())
        .all()
    )
    eventos = [{"ordem": ev.ordem, "tipo": ev.tipo, "texto": ev.texto, "status": ev.status, "pedido_id": ev.pedido_id}
               for ev in linhas]
    return cortes_do_as_run(eventos)


@router.get("/programas/{programa_id}/falas-revisao")
def listar_falas_revisao(
    programa_id: int,
    estado: str | None = None,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Falas que aguardam decisão (F12). Sem `estado`, traz todas. Antes, marca como expiradas as vencidas."""
    _buscar_programa(db, account, programa_id)
    expirar_vencidas(db, account.id, programa_id, datetime.datetime.now(datetime.timezone.utc))
    consulta = db.query(FalaEmRevisao).filter_by(programa_id=programa_id, account_id=account.id)
    if estado:
        consulta = consulta.filter_by(estado=estado)
    return _falas_revisao_json(consulta.order_by(FalaEmRevisao.criado_em.desc()).limit(100).all())


def _decidir_fala_revisao(db: Session, account: Account, programa_id: int, fala_id: int, acao: str) -> dict:
    _buscar_programa(db, account, programa_id)
    try:
        linha = decidir_no_banco(db, account.id, programa_id, fala_id, acao,
                                 datetime.datetime.now(datetime.timezone.utc))
    except RevisaoInvalida as erro:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(erro))
    if linha is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fala não encontrada")
    return _falas_revisao_json([linha])[0]


@router.post("/programas/{programa_id}/falas-revisao/{fala_id}/aprovar")
def aprovar_fala_revisao(
    programa_id: int,
    fala_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    return _decidir_fala_revisao(db, account, programa_id, fala_id, "aprovar")


@router.post("/programas/{programa_id}/falas-revisao/{fala_id}/rejeitar")
def rejeitar_fala_revisao(
    programa_id: int,
    fala_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    return _decidir_fala_revisao(db, account, programa_id, fala_id, "rejeitar")


@router.get("/programas/{programa_id}/pecas-reserva")
def listar_pecas_reserva(
    programa_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Peças de reserva do programa (F11 item 3). Só as aprovadas entram no ar."""
    return _buscar_programa(db, account, programa_id).pecas_reserva or []


@router.put("/programas/{programa_id}/pecas-reserva")
def salvar_pecas_reserva(
    programa_id: int,
    dados: list[dict] = Body(...),
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Substitui a lista. Texto ou tipo alterado volta a "aprovada": false."""
    programa = _buscar_programa(db, account, programa_id)
    try:
        programa.pecas_reserva = normalizar_pecas(dados, atuais=programa.pecas_reserva or [])
    except ValueError as erro:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(erro))
    db.commit()
    return programa.pecas_reserva


@router.post("/programas/{programa_id}/pecas-reserva/{peca_id}/aprovar")
def aprovar_peca_reserva(
    programa_id: int,
    peca_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    programa = _buscar_programa(db, account, programa_id)
    pecas = [dict(p) for p in (programa.pecas_reserva or [])]
    peca = aprovar(pecas, peca_id)
    if peca is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Peça de reserva não encontrada")
    programa.pecas_reserva = pecas
    flag_modified(programa, "pecas_reserva")
    db.commit()
    return peca


@router.put("/programas/{programa_id}", response_model=ProgramaResponse)
def atualizar_programa(
    programa_id: int,
    dados: ProgramaRequest,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    programa = _buscar_programa(db, account, programa_id)
    _validar_conflito_horario(db, account.id, dados, programa_id=programa.id)
    for campo, valor in dados.model_dump().items():
        setattr(programa, campo, valor)
    db.commit()
    db.refresh(programa)
    return programa


@router.get("/formatos", response_model=list[FormatoResponse])
def listar_formatos(account: Account = Depends(get_current_account)):
    """Catálogo de formatos (app.live.formatos): promessa, condução, unidade, roteiro e relógio sugeridos."""
    return [
        FormatoResponse(
            id=f.id, nome=f.nome, promessa=f.promessa, conteudo=f.conteudo, conducao=f.conducao,
            unidade_principal=f.unidade_principal, roteiro_padrao=list(f.roteiro_padrao),
            relogio_padrao=f.relogio_padrao, ia_pode_adicionar_blocos=f.comportamento.ia_pode_adicionar_blocos,
            participacao=f.participacao, temas_revisao=list(f.temas_revisao), reorientacao_s=f.reorientacao_s,
            aliases=list(f.aliases), implementado=f.implementado, requer=f.requer,
        )
        for f in FORMATOS.values()
    ]


@router.get("/relogios/presets", response_model=list[PresetRelogioResponse])
def listar_presets_relogio(account: Account = Depends(get_current_account)):
    """Relogios de referencia A, B e C (pesquisa §9; hipoteses de projeto, ver app/live/relogios)."""
    return [
        PresetRelogioResponse(id=p.id, nome=p.nome, descricao=p.descricao, fonte=p.fonte, nota=p.nota,
                              relogio=p.relogio, totais=totais(p.relogio))
        for p in PRESETS_INFO.values()
    ]


@router.post("/programas/{programa_id}/previa-relogio")
def previa_relogio_programa(
    programa_id: int, dados: dict = Body(...), account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    from zoneinfo import ZoneInfo
    from app.live.previa_relogio import previa
    from app.live.router import _pecas_do_relogio

    programa = _buscar_programa(db, account, programa_id)
    radio = db.get(RadioConfig, programa.radio_config_id)
    try:
        relogio = RelogioHora.model_validate(dados.get("relogio") or programa.relogio_hora)
        data = datetime.date.fromisoformat(dados["data"]) if dados.get("data") else datetime.datetime.now(ZoneInfo(radio.timezone)).date()
    except (ValidationError, ValueError, TypeError) as erro:
        raise HTTPException(status_code=422, detail="Informe uma data e um relógio válidos.") from erro
    resultado = previa(programa, relogio, data, radio.timezone, _pecas_do_relogio(db, account, programa, relogio=relogio))
    from app.live.musical_curado import ativo, candidatos
    if ativo(programa):
        from app.live.validar_catalogo import conferir
        obras = candidatos(programa, set(), set())
        achados = conferir(db, obras)
        resultado["catalogo"] = {"obras_elegiveis": len(obras),
            "pendencias": {tipo: {"quantidade": len(itens), "exemplos": itens[:3]} for tipo, itens in achados.items()}}
        if achados:
            resultado["avisos"].append("Catálogo com pendências antes do ar: " +
                ", ".join(f"{tipo}: {len(itens)}" for tipo, itens in achados.items()) + ".")
    return resultado


@router.put("/programas/{programa_id}/relogio", response_model=ProgramaResponse)
def gravar_relogio_programa(
    programa_id: int,
    dados: dict = Body(...),
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Substitui o relogio da hora do programa inteiro. Relogio invalido = 422 com a mensagem em
    portugues e nada gravado."""
    programa = _buscar_programa(db, account, programa_id)
    try:
        relogio = RelogioHora.model_validate(dados)
    except ValidationError as erro:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=" ".join(mensagens_de_erro(erro))) from erro
    programa.relogio_hora = relogio.model_dump(mode="json")
    db.commit()
    db.refresh(programa)
    logger.info("Relogio do programa gravado: id=%s preset=%s", programa.id, relogio.preset)
    return programa


@router.delete("/programas/{programa_id}/relogio", response_model=ProgramaResponse)
def remover_relogio_programa(
    programa_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Volta o programa a seguir a estrutura_blocos (sem relogio)."""
    programa = _buscar_programa(db, account, programa_id)
    programa.relogio_hora = None
    db.commit()
    db.refresh(programa)
    return programa


@router.delete("/programas/{programa_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_programa(
    programa_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    programa = _buscar_programa(db, account, programa_id)
    from app.whatsapp.arquivo import arquivar_programa
    arquivar_programa(db, programa.id)
    from app.models.mensagem_ouvinte import MensagemOuvinte
    from app.whatsapp.atendimento import registrar_evento
    for pedido in db.query(FilaAoVivo).filter_by(programa_id=programa.id).all():
        if pedido.estado in ("recebido", "em_fila", "aguardando_revisao", "selecionado"):
            pedido.estado = "nao_atendido"
            pedido.motivo = "Programa excluído"
            pedido.selecao_token = None
        registrar_evento(pedido, "programa_excluido", programa_anterior=programa.id)
        pedido.programa_id = None
    db.query(MensagemOuvinte).filter_by(programa_id=programa.id, estado="pendente").update({"estado": "expirada"})
    db.query(MensagemOuvinte).filter_by(programa_id=programa.id).update({"programa_id": None})
    db.flush()
    db.query(ProgramaRadialista).filter_by(programa_id=programa.id).delete()
    db.query(MusicaHistorico).filter_by(programa_id=programa.id).delete()
    db.query(TemaHistorico).filter_by(programa_id=programa.id).delete()
    # FK pra programas.id sem ON DELETE CASCADE (ver app.models.noticia_historico/
    # assunto_programa) -- sem isso o DELETE de baixo estoura ForeignKeyViolation em qualquer
    # programa que ja' tenha historico de noticia ou assunto casado (achado testando o fluxo
    # ao vivo do banco de assuntos, ver plano-assuntos.md).
    db.query(NoticiaHistorico).filter_by(programa_id=programa.id).delete()
    db.query(AssuntoPrograma).filter_by(programa_id=programa.id).delete()
    db.query(PromessaNoAr).filter_by(programa_id=programa.id).delete()  # F4, mesma FK sem cascata
    db.query(AsRunEvento).filter_by(programa_id=programa.id).delete()  # F11, idem
    from app.live.gravacao import excluir_gravacoes_programa
    excluir_gravacoes_programa(db, account.id, programa.id)
    db.query(FalaEmRevisao).filter_by(programa_id=programa.id).delete()  # F12, idem
    excluir_dados_do_programa(db, account.id, programa.id)
    db.delete(programa)
    db.commit()
    logger.info("Programa excluido: id=%s account_id=%s", programa_id, account.id)


@router.get("/programas/{programa_id}/radialistas", response_model=list[RadialistaProgramaResponse])
def listar_radialistas_programa(
    programa_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Roster completo do programa (dono + co-apresentadores) pro dialogo multi-voz do ao vivo."""
    programa = _buscar_programa(db, account, programa_id)
    dono = _buscar_radialista(db, account, programa.radio_config_id)
    vinculos = (
        db.query(ProgramaRadialista)
        .filter_by(programa_id=programa.id)
        .order_by(ProgramaRadialista.ordem.asc(), ProgramaRadialista.id.asc())
        .all()
    )
    vinculo_dono = next((v for v in vinculos if v.radio_config_id == dono.id), None)

    resultado = [_resposta_vinculo_radialista(dono, vinculo_dono, True)]
    for vinculo in vinculos:
        if vinculo.radio_config_id == dono.id:
            continue
        co_apresentador = _buscar_radialista(db, account, vinculo.radio_config_id)
        resultado.append(_resposta_vinculo_radialista(co_apresentador, vinculo, False))
    return resultado


@router.put("/programas/{programa_id}/radialistas/{radio_config_id}", response_model=RadialistaProgramaResponse)
def definir_radialista_programa(
    programa_id: int,
    radio_config_id: int,
    dados: RadialistaProgramaRequest,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    """Cria ou atualiza o papel/comportamento de um radialista dentro do programa.

    Funciona tanto pro dono (customiza papel/comportamento dele) quanto pra
    co-apresentadores novos -- so estes ultimos contam pro limite do plano.
    """
    programa = _buscar_programa(db, account, programa_id)
    radialista = _buscar_radialista(db, account, radio_config_id)
    e_dono = radialista.id == programa.radio_config_id

    vinculo = (
        db.query(ProgramaRadialista)
        .filter_by(programa_id=programa.id, radio_config_id=radialista.id)
        .first()
    )
    if vinculo is None:
        if not e_dono:
            if not radialista.ativo:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Radialista inativo")
            _validar_limite_radialistas_programa(db, account, programa)
        vinculo = ProgramaRadialista(programa_id=programa.id, radio_config_id=radialista.id)
        db.add(vinculo)

    vinculo.papel = dados.papel
    vinculo.comportamento = dados.comportamento
    # Campo ausente no corpo mantém o papel de bancada atual (salvar papel/comportamento não o apaga).
    if "papel_bancada" in dados.model_fields_set:
        try:
            vinculo.papel_bancada = validar_papel_bancada(dados.papel_bancada)
        except ValueError as erro:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(erro))
    db.commit()
    db.refresh(vinculo)
    return _resposta_vinculo_radialista(radialista, vinculo, e_dono)


@router.delete("/programas/{programa_id}/radialistas/{radio_config_id}", status_code=status.HTTP_204_NO_CONTENT)
def remover_radialista_programa(
    programa_id: int,
    radio_config_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    programa = _buscar_programa(db, account, programa_id)
    if radio_config_id == programa.radio_config_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nao e possivel remover o radialista dono do programa",
        )
    vinculo = (
        db.query(ProgramaRadialista).filter_by(programa_id=programa.id, radio_config_id=radio_config_id).first()
    )
    if vinculo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vinculo nao encontrado")
    db.delete(vinculo)
    db.commit()


class FonteNoticiaRequest(BaseModel):
    nome: str
    url_feed: str = ""
    tipo: Literal["oficial", "imprensa", "assessoria"] = "imprensa"
    peso: float = 1.0
    ativa: bool = True


class FonteNoticiaResponse(FonteNoticiaRequest):
    id: int

    model_config = {"from_attributes": True}


def _buscar_fonte_noticia(db: Session, account: Account, fonte_id: int) -> FonteNoticia:
    fonte = db.query(FonteNoticia).filter_by(id=fonte_id, account_id=account.id).first()
    if fonte is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fonte de notícia não encontrada")
    return fonte


@router.get("/fontes-noticia", response_model=list[FonteNoticiaResponse])
def listar_fontes_noticia(account: Account = Depends(get_current_account), db: Session = Depends(get_db)):
    return db.query(FonteNoticia).filter_by(account_id=account.id).order_by(FonteNoticia.id.asc()).all()


@router.post("/fontes-noticia", response_model=FonteNoticiaResponse, status_code=status.HTTP_201_CREATED)
def criar_fonte_noticia(
    dados: FonteNoticiaRequest,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    fonte = FonteNoticia(account_id=account.id, **dados.model_dump())
    db.add(fonte)
    db.commit()
    db.refresh(fonte)
    logger.info("Fonte de notícia criada: id=%s account_id=%s", fonte.id, account.id)
    return fonte


@router.post(
    "/fontes-noticia/seeds",
    response_model=list[FonteNoticiaResponse],
    status_code=status.HTTP_201_CREATED,
)
def criar_fontes_noticia_seed(account: Account = Depends(get_current_account), db: Session = Depends(get_db)):
    """Cria o conjunto padrão de fontes oficiais a partir da cidade da conta (ver
    app.news.seeds_fontes) -- nasce sem URL de feed, cabe à rádio completar antes de entrar na
    coleta do worker (ver app.news.worker)."""
    return criar_seeds_fontes(db, account)


@router.put("/fontes-noticia/{fonte_id}", response_model=FonteNoticiaResponse)
def atualizar_fonte_noticia(
    fonte_id: int,
    dados: FonteNoticiaRequest,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    fonte = _buscar_fonte_noticia(db, account, fonte_id)
    for campo, valor in dados.model_dump().items():
        setattr(fonte, campo, valor)
    db.commit()
    db.refresh(fonte)
    return fonte


@router.delete("/fontes-noticia/{fonte_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_fonte_noticia(
    fonte_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    fonte = _buscar_fonte_noticia(db, account, fonte_id)
    db.delete(fonte)
    db.commit()
