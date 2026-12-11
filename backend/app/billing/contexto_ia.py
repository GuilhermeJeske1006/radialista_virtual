"""Atribuição de custos por request, incluindo dependências sync e streaming."""
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from dataclasses import dataclass, field
from uuid import uuid4
from threading import Lock
from copy import copy
from functools import partial, wraps
import inspect


@dataclass
class ContaIA:
    id: int | None = None
    plano: str | None = None
    operacao: str = field(default_factory=lambda: str(uuid4()))
    funcionalidade: str = ""
    canal: str = "painel"
    programa_id: int | None = None
    ocorrencia: str | None = None
    fase: str | None = None
    # Assistente de suporte é custo da operação, absorvido pela Locufy: sem
    # cobrança nem bloqueio (conta inadimplente precisa perguntar como regularizar).
    faturavel: bool = True
    isenta: bool = False
    usos_isentos: list[str] = field(default_factory=list)
    etapa: list[int] = field(default_factory=lambda: [0])
    lock: Lock = field(default_factory=Lock)
    # Lista compartilhada entre cópias da mesma operação (threads do pool).
    recusas: list = field(default_factory=list)

    def proxima_etapa(self):
        with self.lock:
            self.etapa[0] += 1
            return self.etapa[0]


atual: ContextVar[ContaIA | None] = ContextVar("conta_ia", default=None)

# Rótulo comercial do extrato e da linha da fatura -- nunca o path cru com IDs, que
# fragmentaria a fatura por programa. Serviços chamados também sobrescrevem
# (atendimento_whatsapp, vinhetas, roteiros_automaticos, amostra_personalizada).
_FUNCIONALIDADE_POR_PREFIXO = {
    "live": "programa_ao_vivo",
    "tts": "locucao",
    "config": "configuracao_ia",
    "onboarding": "configuracao_ia",
    "patrocinadores": "patrocinadores",
    "biblioteca-audio": "vinhetas",
    "categorias-vinheta": "vinhetas",
    "topics": "roteiros",
    "ouvintes": "participacao_ouvintes",
    "suporte": "suporte",
    "webhook": "atendimento_whatsapp",
}
_NAO_FATURAVEIS = {"suporte"}


def funcionalidade_da_rota(path):
    partes = [p for p in (path or "").split("/") if p]
    if not partes:
        return "tarefa"
    if partes[-1] == "tts":
        return "locucao"
    return _FUNCIONALIDADE_POR_PREFIXO.get(partes[0], partes[0][:80])


class ContextoIAMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        funcionalidade = funcionalidade_da_rota(scope.get("path"))
        conta = ContaIA(funcionalidade=funcionalidade, faturavel=funcionalidade not in _NAO_FATURAVEIS)
        headers = dict(scope.get('headers', []))
        if headers.get(b'idempotency-key'):
            from hashlib import sha256
            conta.operacao = sha256(scope.get('path', '').encode() + b':' + headers[b'idempotency-key']).hexdigest()
        token = atual.set(conta)
        sucesso = False
        status = 500
        substituida = False

        async def enviar(message):
            nonlocal status, substituida
            if message['type'] == 'http.response.start':
                status = message['status']
                # Rotas que convertem qualquer exceção em 502 esconderiam limite esgotado,
                # inadimplência ou tarifa ausente atrás de "tente de novo".
                if status >= 500 and conta.recusas:
                    recusa = conta.recusas[-1]
                    status, substituida = recusa.status_code, True
                    import json
                    corpo = json.dumps({'detail': recusa.detail}, ensure_ascii=False, default=str).encode()
                    await send({'type': 'http.response.start', 'status': status, 'headers': [
                        (b'content-type', b'application/json'), (b'content-length', str(len(corpo)).encode())]})
                    await send({'type': 'http.response.body', 'body': corpo})
                    return
            elif substituida:
                return
            await send(message)
        try:
            from app.guardrails.provedores import contexto_capacidade
            ao_vivo = scope.get("path", "").startswith("/live/")
            with contexto_capacidade(prioridade=0 if ao_vivo else 1, timeout_s=65 if ao_vivo else None):
                await self.app(scope, receive, enviar)
            sucesso = status < 400
        finally:
            try:
                encerrar_contexto(sucesso)
            finally:
                atual.reset(token)


def _isenta(account):
    # `is True`: só a coluna booleana libera; objetos sem o campo seguem cobrados.
    return getattr(account, "cobranca_isenta", False) is True


def identificar(account):
    # O objeto pertence somente a esta request. Mutação permite que a dependência
    # executada pelo threadpool comunique a conta à rota e ao streaming.
    conta = atual.get()
    if conta is not None:
        conta.id, conta.plano = account.id, account.plano
        if _isenta(account):
            conta.faturavel = False
            conta.isenta = True


@contextmanager
def contexto_conta(account):
    token = atual.set(ContaIA(account.id, account.plano, faturavel=not _isenta(account),
                             isenta=_isenta(account)))
    sucesso = False
    try:
        yield
        sucesso = True
    finally:
        try:
            encerrar_contexto(sucesso)
        finally:
            atual.reset(token)


def tarefa_com_contexto(func, *args, **kwargs):
    """Capture no chamador, antes de entregar a outra thread; um contexto por tarefa.
    Mesma operação do chamador: use somente quando ele aguarda o resultado."""
    ctx = copy_context()
    conta = atual.get()
    if conta:
        ctx.run(atual.set, copy(conta))
    return partial(ctx.run, partial(func, *args, **kwargs))


def tarefa_independente(func, *args, **kwargs):
    """Thread solta que pode terminar depois da request: operação própria, entregue
    pelo próprio resultado. Com a operação do chamador, o uso ficaria 'medido' para
    sempre e travaria o fechamento do ciclo."""
    ctx = copy_context()
    conta = atual.get()
    if conta:
        filha = copy(conta)
        filha.operacao, filha.etapa, filha.lock, filha.recusas = str(uuid4()), [0], Lock(), []
        ctx.run(atual.set, filha)

    def executar():
        sucesso = False
        try:
            resultado = func(*args, **kwargs)
            sucesso = True
            return resultado
        finally:
            encerrar_contexto(sucesso)
    return partial(ctx.run, executar)


def por_conta(funcionalidade):
    """Escopo explícito para jobs que recebem Account, inclusive chamadas fora de HTTP.
    `funcionalidade` é o rótulo comercial do extrato e da fatura (nunca o nome do módulo)."""
    def decorar(func):
        signature = inspect.signature(func)

        @wraps(func)
        def executar(*args, **kwargs):
            argumentos = signature.bind(*args, **kwargs).arguments
            account = argumentos["account"]
            from app.guardrails.provedores import contexto_capacidade
            with contexto_conta(account), contexto_capacidade(prioridade=0 if funcionalidade == "programa_ao_vivo" else 2):
                atual.get().canal = "worker"
                atual.get().funcionalidade = funcionalidade
                if argumentos.get("programa") is not None:
                    selecionar_programa(argumentos["programa"])
                atual.get().fase = "preparacao"
                return func(*args, **kwargs)
        return executar
    return decorar


def selecionar_programa(programa, funcionalidade=None, *, ocorrencia=None):
    conta = atual.get()
    if conta:
        if conta.programa_id != programa.id:
            conta.ocorrencia = None
        conta.programa_id = programa.id
        if ocorrencia is not None:
            conta.ocorrencia = ocorrencia
        if funcionalidade:
            conta.funcionalidade = funcionalidade


@contextmanager
def atribuicao_preparacao(programa):
    """Atribui a origem de material reutilizável sem debitá-lo de uma edição específica."""
    conta = atual.get()
    if conta is None:
        yield
        return
    filha = copy(conta)
    filha.programa_id = programa.id if programa is not None else None
    filha.ocorrencia = None
    filha.fase = "preparacao_compartilhada"
    token = atual.set(filha)
    try:
        yield
    finally:
        atual.reset(token)


def encerrar_contexto(sucesso):
    from app.config.settings import settings
    conta = atual.get()
    # A isenção mede o custo, mas jamais acumula exposição ou cria preço faturável.
    if not (settings.ia_medicao_habilitada or settings.ia_orcamento_bloquear) or not conta or not conta.id \
            or (not conta.faturavel and not conta.usos_isentos):
        return
    from app.billing.consumo_ia import SessionLocal
    from app.billing.flex import entregar_operacao, entregar_operacao_isenta
    from app.models.consumo_flex import UsoIA
    from sqlalchemy import select
    with SessionLocal() as db, db.begin():
        if db.scalar(select(UsoIA.id).where(UsoIA.account_id == conta.id, UsoIA.operacao == conta.operacao).limit(1)):
            if conta.isenta:
                entregar_operacao_isenta(db, conta.id, conta.operacao, sucesso)
            else:
                entregar_operacao(db, conta.id, conta.operacao, sucesso)
