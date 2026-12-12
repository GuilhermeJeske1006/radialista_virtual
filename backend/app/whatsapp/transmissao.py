"""Contexto público só é publicado após confirmação do player autorizado."""
import datetime
import inspect
import re
import uuid
from functools import wraps
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Annotated, Literal
from app.auth.dependencies import get_current_account
from app.db.database import get_db
from app.live.reservas import liberar_faixas
from app.models.programa import Programa
from app.models.radio_config import RadioConfig
from app.models.as_run_evento import AsRunEvento
from app.models.canal_whatsapp import BlocoReproduzido, EstadoTransmissao, DiscussaoPrograma, agora
from app.whatsapp.eventos import registrar

router = APIRouter(prefix="/ouvintes/transmissao", tags=["ouvintes"])


def utc(valor):
    return valor.replace(tzinfo=datetime.timezone.utc)


_ESTADOS_FINAIS = ("concluido", "falhou", "interrompido", "cancelado")
_MAX_RETORNOS_TARDIOS = 5


def _planejadas(resultado) -> list[dict]:
    """Faixas que o bloco pôs na fila do player, com a identidade anunciada."""
    faixas = getattr(resultado, "musicas", None) or []
    planejadas = [{"video_id": f.video_id, "titulo": f.titulo, "canal": f.canal} for f in faixas]
    if not planejadas and resultado.video_id:
        planejadas = [{"video_id": resultado.video_id, "titulo": resultado.titulo_musica or "", "canal": ""}]
    return planejadas


def descartar_bloco(db, bloco, motivo: str) -> None:
    """Bloco preparado que não vai ao ar: libera as faixas reservadas e marca o as-run. Não faz commit."""
    bloco.estado = "cancelado"
    bloco.atualizado_em = agora()
    bloco.reproducao = {**(bloco.reproducao or {}), "fim_em": agora().isoformat(), "motivo": motivo}
    liberar_faixas(db, bloco)
    evento_id = (bloco.reproducao or {}).get("as_run_evento_id")
    if evento_id:
        evento = db.get(AsRunEvento, evento_id)
        if evento is not None and evento.status == "enviado":
            evento.status = "cancelado"
    if bloco.tipo == "encerramento":
        for filha in db.query(BlocoReproduzido).filter_by(programa_id=bloco.programa_id,
                ocorrencia=bloco.ocorrencia, estado="preparado", tipo="vinheta").all():
            if (filha.reproducao or {}).get("bloco_pai_id") == bloco.id:
                descartar_bloco(db, filha, motivo)


def acompanhar_geracao(func):
    @wraps(func)
    def executar(*args, **kwargs):
        resultado = func(*args, **kwargs)
        parametros = inspect.signature(func).bind(*args, **kwargs).arguments
        db, account = parametros.get("db"), parametros.get("account")
        if db is None or account is None:
            return resultado
        programa = db.get(Programa, parametros["programa_id"])
        radio = db.get(RadioConfig, programa.radio_config_id)
        from app.whatsapp.atendimento import ocorrencia
        fala = resultado.fala or ""
        perguntas = re.findall(r"[^.!?\n]+\?", fala)
        from app.live.relogio import CONFIG_PADRAO, instante_previsto, ler_inicio_previsto
        previsto, aceito = instante_previsto(
            ler_inicio_previsto(getattr(parametros.get("dados"), "inicio_previsto", None)),
            datetime.datetime.now(datetime.timezone.utc), CONFIG_PADRAO)
        bloco = BlocoReproduzido(
            account_id=account.id, programa_id=programa.id, ocorrencia=ocorrencia(programa, radio.timezone),
            token=uuid.uuid4().hex, tipo=resultado.tipo, fala=fala[:16000],
            assunto_id=getattr(resultado, "assunto_id", None),
            assunto={"titulo": getattr(resultado, "assunto_titulo", None),
                     "pergunta": perguntas[-1].strip() if perguntas else ""},
            musica={"titulo": resultado.titulo_musica, "planejadas": _planejadas(resultado)}
            if resultado.video_id else {},
            reproducao={"inicio_previsto": previsto.isoformat() if aceito else None},
        )
        db.add(bloco)
        db.flush()
        resultado.bloco_id, resultado.bloco_token = bloco.id, bloco.token
        resultado.bloco_programa_id = programa.id
        db.commit()
        return resultado
    return executar


def contexto_publico(db, account_id, programa_id):
    programa = db.get(Programa, programa_id)
    if not programa:
        return None
    radio = db.get(RadioConfig, programa.radio_config_id)
    if radio.account_id != account_id:
        return None
    from app.whatsapp.atendimento import ocorrencia
    atual = ocorrencia(programa, radio.timezone)
    bloco = db.query(BlocoReproduzido).filter_by(account_id=account_id, programa_id=programa_id,
        ocorrencia=atual, estado="concluido").order_by(BlocoReproduzido.atualizado_em.desc()).first()
    if not bloco or agora() - utc(bloco.atualizado_em) > datetime.timedelta(minutes=30):
        return None
    discussao = db.query(DiscussaoPrograma).filter_by(programa_id=programa_id, ocorrencia=atual,
        estado="aberta").order_by(DiscussaoPrograma.id.desc()).first()
    return {"bloco_id": bloco.id, "programa_id": programa_id, "ocorrencia": atual,
            "fala_confirmada": bloco.fala, "assunto": bloco.assunto.get("titulo"),
            "musica": {k: v for k, v in (bloco.musica or {}).items() if k in ("titulo", "executadas")},
            "confirmado_em": bloco.atualizado_em.isoformat(),
            "discussao_id": discussao.id if discussao and agora() - utc(discussao.criado_em) < datetime.timedelta(minutes=30) else None,
            "pergunta": discussao.pergunta if discussao and agora() - utc(discussao.criado_em) < datetime.timedelta(minutes=30) else None}


class FaixaExecutada(BaseModel):
    video_id: str = Field(min_length=1, max_length=64)
    titulo: str = Field(max_length=300)
    canal: str = Field(default="", max_length=180)
    duracao_segundos: int | None = Field(default=None, ge=0, le=86400)


class TentativaFaixa(BaseModel):
    """Uma tentativa de pôr uma faixa no ar: a planejada ou a substituta dela."""

    video_id: str = Field(min_length=1, max_length=64)
    titulo: str = Field(default="", max_length=300)
    resultado: Literal["concluida", "falhou", "interrompida"]
    iniciou: bool = False
    motivo: str | None = Field(default=None, max_length=80, pattern=r"^[a-z0-9_:-]+$")
    segundos: float | None = Field(default=None, ge=0, le=86400)
    substituta: bool = False
    # ponto de passagem usado e como a faixa acaba (ficha de áudio)
    fim_planejado_s: float | None = Field(default=None, ge=0, le=86400)
    tipo_final: Literal["fade", "seco", "coda"] | None = None


class Silencio(BaseModel):
    """Tempo sem voz nem música em primeiro plano antes de um som entrar."""

    antes: Literal["voz", "musica"]
    ms: int = Field(ge=0, le=86_400_000)


class DiagnosticoPlayer(BaseModel):
    evento: Literal["heartbeat", "visibilitychange", "pagehide", "online", "offline"]
    visibilidade: Literal["visible", "hidden"]
    online: bool
    atraso_timer_ms: int = Field(ge=0, le=86_400_000)
    executor: bool = False
    voz_s: float | None = Field(default=None, ge=0, le=86400, allow_inf_nan=False)


class EventoPlayer(BaseModel):
    token: str
    player_id: str = Field(min_length=8, max_length=100)
    estado: Literal["reproduzindo", "concluido", "falhou", "interrompido", "heartbeat"]
    duracao_s: float | None = Field(default=None, ge=0, le=86400)
    motivo: str | None = Field(default=None, max_length=80, pattern=r"^[a-z0-9_:-]+$")
    faixas_executadas: list[FaixaExecutada] = Field(default_factory=list, max_length=3)
    falhas: list[Annotated[str, Field(max_length=80, pattern=r"^[a-z0-9_:-]+$")]] = Field(default_factory=list, max_length=8)
    # None = painel que não relata tentativas: nenhuma reserva é desfeita ao fim do bloco.
    tentativas: list[TentativaFaixa] | None = Field(default=None, max_length=8)
    silencios: list[Silencio] = Field(default_factory=list, max_length=8)
    cama: str | None = Field(default=None, max_length=200)
    diagnostico: DiagnosticoPlayer | None = None


def _fechar_faixas(db, bloco, dados: "EventoPlayer") -> None:
    """Registra as tentativas, desfaz a reserva das planejadas que nunca começaram e marca anúncio divergente."""
    bloco.reproducao = {**(bloco.reproducao or {}), "tentativas": [t.model_dump() for t in dados.tentativas]}
    planejadas = [f["video_id"] for f in (bloco.musica or {}).get("planejadas") or ()]
    comecaram = {t.video_id for t in dados.tentativas if t.iniciou or t.resultado == "concluida"}
    liberar_faixas(db, bloco, set(planejadas) - comecaram)
    # Anunciada, tentada e nunca iniciada. Faixa interrompida por pausa começou, então não diverge.
    tentadas = {t.video_id for t in dados.tentativas}
    if bloco.fala.strip() and planejadas and planejadas[0] in tentadas and planejadas[0] not in comecaram:
        bloco.reproducao = {**bloco.reproducao, "anuncio_divergente": True}


class CancelamentoPreparo(BaseModel):
    token: str


@router.post("/blocos/{bloco_id}/cancelar")
def cancelar_preparo(bloco_id: int, dados: CancelamentoPreparo, account=Depends(get_current_account),
                     db=Depends(get_db)):
    """O painel descartou um bloco que ainda não tocou. Repetir o pedido não muda nada."""
    bloco = db.query(BlocoReproduzido).filter_by(id=bloco_id, account_id=account.id).first()
    if not bloco or dados.token != bloco.token:
        raise HTTPException(404, "Bloco não encontrado")
    db.query(Programa).filter_by(id=bloco.programa_id).with_for_update(key_share=True).first()
    db.refresh(bloco, with_for_update=True)
    if bloco.estado == "preparado":
        descartar_bloco(db, bloco, "preparo_cancelado")
        db.commit()
    return {"estado": bloco.estado}


def reservar_player(db, account_id, radio_id, programa_id, player_id):
    """Reserva antes da IA, com transação curta; outra aba não gera um segundo programa."""
    def reservar():
        programa = db.query(Programa).join(RadioConfig, Programa.radio_config_id == RadioConfig.id).filter(
            Programa.id == programa_id, RadioConfig.id == radio_id, RadioConfig.account_id == account_id,
        ).with_for_update(key_share=True, of=Programa).first()
        if not programa:
            raise HTTPException(404, "Programa não encontrado")
        estado = db.get(EstadoTransmissao, programa_id)
        prazo = 120 if estado and estado.bloco_id is None else 60
        if estado and estado.player_id != player_id and agora() - utc(estado.heartbeat_em) < datetime.timedelta(seconds=prazo):
            raise HTTPException(409, "Outro player está transmitindo este programa")
        if estado is None:
            from app.whatsapp.atendimento import ocorrencia
            radio = db.get(RadioConfig, radio_id)
            estado = EstadoTransmissao(programa_id=programa_id, player_id=player_id,
                                      ocorrencia=ocorrencia(programa, radio.timezone))
            db.add(estado)
        estado.player_id, estado.heartbeat_em = player_id, agora()
        db.commit()
    from app.db.repetir_transacao import repetir_transacao
    return repetir_transacao(db, reservar)


@router.post("/blocos/{bloco_id}/eventos")
def evento_player(bloco_id: int, dados: EventoPlayer, account=Depends(get_current_account), db=Depends(get_db)):
    from app.db.repetir_transacao import repetir_transacao
    return repetir_transacao(db, lambda: _evento_player(bloco_id, dados, account, db))


def _evento_player(bloco_id, dados, account, db):
    # Todos os comandos de um programa têm a mesma ordem de locks.
    bloco = db.query(BlocoReproduzido).filter_by(id=bloco_id, account_id=account.id).first()
    if not bloco:
        raise HTTPException(404, "Bloco não encontrado")
    # NO KEY UPDATE serializa players sem bloquear os KEY SHARE das FKs do /proxima.
    programa = db.query(Programa).filter_by(id=bloco.programa_id).with_for_update(key_share=True).one()
    db.refresh(bloco, with_for_update=True)
    radio = db.get(RadioConfig, programa.radio_config_id)
    from app.whatsapp.atendimento import ocorrencia
    if dados.token != bloco.token or bloco.ocorrencia != ocorrencia(programa, radio.timezone):
        raise HTTPException(409, "Token ou transmissão não corresponde ao bloco")
    if bloco.estado == "cancelado":
        raise HTTPException(409, "Preparo descartado; gere um novo bloco")
    if bloco.estado in _ESTADOS_FINAIS:
        if bloco.player_id != dados.player_id:
            raise HTTPException(409, "Bloco pertence a outro player")
        # O primeiro desfecho vale. Um retorno diferente que chega depois fica só no diagnóstico.
        if dados.estado not in ("heartbeat", bloco.estado):
            tardios = list((bloco.reproducao or {}).get("tardios") or ())
            if len(tardios) < _MAX_RETORNOS_TARDIOS and dados.estado not in [t["estado"] for t in tardios]:
                tardios.append({"estado": dados.estado, "em": agora().isoformat(), "motivo": dados.motivo})
                bloco.reproducao = {**(bloco.reproducao or {}), "tardios": tardios}
                db.commit()
        return {"estado": bloco.estado}
    estado = db.get(EstadoTransmissao, programa.id)
    if estado and estado.player_id != dados.player_id and agora() - utc(estado.heartbeat_em) < datetime.timedelta(seconds=60):
        raise HTTPException(409, "Outro player está transmitindo este programa")
    if dados.estado == "reproduzindo":
        if agora() - utc(bloco.criado_em) > datetime.timedelta(minutes=40):
            raise HTTPException(409, "Preparo expirado; gere um novo bloco")
        # Troca de bloco encerra o anterior abandonado; nunca marca como concluído.
        if estado and estado.bloco_id and estado.bloco_id != bloco.id:
            anterior = db.get(BlocoReproduzido, estado.bloco_id)
            if anterior and anterior.estado == "reproduzindo":
                anterior.estado = "interrompido"
                anterior.atualizado_em = agora()
                anterior.reproducao = {**(anterior.reproducao or {}),
                    "fim_em": agora().isoformat(), "motivo": "substituido_por_outro_bloco"}
        expirados = db.query(BlocoReproduzido).filter(
            BlocoReproduzido.programa_id == programa.id, BlocoReproduzido.account_id == account.id,
            BlocoReproduzido.estado == "preparado",
            BlocoReproduzido.criado_em < agora() - datetime.timedelta(minutes=40)).all()
        for expirado in expirados:
            descartar_bloco(db, expirado, "preparo_expirado")
        # O player toca na ordem de preparo: o que ficou para trás deste bloco foi descartado por ele.
        for pulado in db.query(BlocoReproduzido).filter(
                BlocoReproduzido.programa_id == programa.id, BlocoReproduzido.account_id == account.id,
                BlocoReproduzido.ocorrencia == bloco.ocorrencia, BlocoReproduzido.estado == "preparado",
                BlocoReproduzido.id < bloco.id).all():
            descartar_bloco(db, pulado, "preparo_descartado")
        if estado is None:
            estado = EstadoTransmissao(programa_id=programa.id, ocorrencia=bloco.ocorrencia, player_id=dados.player_id)
            db.add(estado)
        estado.player_id, estado.bloco_id, estado.heartbeat_em = dados.player_id, bloco.id, agora()
        estado.ocorrencia = bloco.ocorrencia
        bloco.player_id, bloco.estado = dados.player_id, "reproduzindo"
        bloco.reproducao = {"inicio_em": agora().isoformat(), **(bloco.reproducao or {})}
    else:
        if not estado or estado.player_id != dados.player_id or estado.bloco_id != bloco.id or bloco.estado != "reproduzindo":
            raise HTTPException(409, "O bloco não está em reprodução neste player")
        estado.heartbeat_em = agora()
        if dados.estado != "heartbeat":
            bloco.estado = dados.estado
            bloco.reproducao = {**(bloco.reproducao or {}), "fim_em": agora().isoformat(),
                "duracao_s": dados.duracao_s, "motivo": dados.motivo,
                "falhas": [f[:80] for f in dados.falhas]}
            if dados.silencios:
                bloco.reproducao = {**bloco.reproducao, "silencios": [s.model_dump() for s in dados.silencios]}
            if dados.cama:
                bloco.reproducao = {**bloco.reproducao, "cama": dados.cama}
            if dados.faixas_executadas:
                executadas = [f.model_dump() for f in dados.faixas_executadas]
                bloco.musica = {**(bloco.musica or {}), "executadas": executadas,
                                "titulo": executadas[-1]["titulo"]}
            if dados.tentativas is not None:
                _fechar_faixas(db, bloco, dados)
    bloco.atualizado_em = agora()
    if dados.diagnostico:
        diagnosticos = list((bloco.reproducao or {}).get("diagnosticos") or ())
        diagnosticos.append({**dados.diagnostico.model_dump(), "em": agora().isoformat()})
        bloco.reproducao = {**(bloco.reproducao or {}), "diagnosticos": diagnosticos[-12:]}
    if bloco.estado == "concluido":
        if bloco.assunto_id:
            from app.models.canal_whatsapp import ContribuicaoOuvinte
            contribuicoes = db.query(ContribuicaoOuvinte).filter_by(account_id=account.id,
                programa_id=programa.id, ocorrencia=bloco.ocorrencia, assunto_id=bloco.assunto_id,
                estado="aprovada").all()
            for contribuicao in contribuicoes:
                contribuicao.estado = "utilizada"
                registrar(db, account.id, "conversa.atualizada", conversa_id=contribuicao.conversa_id,
                          contribuicao_id=contribuicao.id, estado="utilizada")
        pergunta = bloco.assunto.get("pergunta")
        if pergunta and bloco.tipo in ("comentario", "chamada_ouvinte", "abertura"):
            db.query(DiscussaoPrograma).filter_by(programa_id=programa.id, estado="aberta").update({"estado": "encerrada"})
            db.add(DiscussaoPrograma(account_id=account.id, programa_id=programa.id, ocorrencia=bloco.ocorrencia,
                bloco_id=bloco.id, assunto_id=bloco.assunto_id, pergunta=pergunta))
    registrar(db, account.id, "bloco.atualizado", bloco_id=bloco.id, programa_id=programa.id, estado=bloco.estado)
    db.commit()
    return {"estado": bloco.estado}


@router.get("/programas/{programa_id}/contexto")
def obter_contexto(programa_id: int, account=Depends(get_current_account), db=Depends(get_db)):
    programa = db.get(Programa, programa_id)
    if not programa or db.get(RadioConfig, programa.radio_config_id).account_id != account.id:
        raise HTTPException(404, "Programa não encontrado")
    estado = db.get(EstadoTransmissao, programa_id)
    ativo = bool(estado and agora() - utc(estado.heartbeat_em) < datetime.timedelta(seconds=60))
    return {"player_ativo": ativo, "estado": "player_ativo" if ativo else "estado_desconhecido",
            "heartbeat_em": estado.heartbeat_em.isoformat() if estado else None,
            "segundos_sem_sinal": max(0, (agora() - utc(estado.heartbeat_em)).total_seconds()) if estado else None,
            "contexto": contexto_publico(db, account.id, programa_id)}
