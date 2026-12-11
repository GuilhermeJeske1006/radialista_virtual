"""Ponto único de medição usado pelos adaptadores dos provedores."""
from fastapi import HTTPException
from app.billing.contexto_ia import atual
from app.billing.flex import autorizar, finalizar, registrar_isento
from app.config.settings import settings
from app.db.database import SessionLocal


def reservar(tipo, modelo, usd=0, *, unidades_max=None):
    if not settings.ia_medicao_habilitada and not settings.ia_orcamento_bloquear:
        return None
    conta = atual.get()
    if conta and not conta.faturavel and not conta.isenta:
        return None
    if not conta or conta.id is None:
        raise HTTPException(503, 'Geração sem conta atribuída')
    if unidades_max is None:
        raise HTTPException(503, 'Adaptador sem medição de unidades')
    argumentos = dict(operacao=conta.operacao, funcionalidade=conta.funcionalidade or tipo,
        chave=f"{conta.operacao}:{conta.proxima_etapa()}", canal=conta.canal,
        contexto={'programa_id': conta.programa_id, 'ocorrencia': conta.ocorrencia, 'fase': conta.fase})
    if conta.isenta:
        try:
            with SessionLocal() as db, db.begin():
                identificador = registrar_isento(db, conta.id, tipo, modelo, **argumentos)
            conta.usos_isentos.append(identificador)
            return identificador
        except Exception:
            # Falha do registro interno não interrompe a operação isenta.
            import logging
            logging.getLogger(__name__).warning('uso_isento_sem_registro modelo=%s tipo=%s', modelo, tipo,
                                                exc_info=True)
            return None
    try:
        with SessionLocal() as db, db.begin():
            return autorizar(db, conta.id, tipo, modelo, unidades_max, **argumentos)
    except HTTPException as exc:
        conta.recusas.append(exc)
        raise


def origem_do_uso() -> str:
    """Campos de atribuição das linhas de consumo, inclusive custo absorvido de conta isenta."""
    conta = atual.get()
    if conta is None:
        return "conta=- programa=- funcionalidade=- operacao=- isenta=0"
    return (f"conta={conta.id or '-'} programa={conta.programa_id or '-'} "
            f"funcionalidade={conta.funcionalidade or '-'} operacao={conta.operacao} isenta={int(not conta.faturavel)}")


def concluir(identificador, usd=None, unidades=None, *, entregue=None, request_id=None):
    if identificador is None:
        return
    with SessionLocal() as db, db.begin():
        from app.models.consumo_flex import UsoIA
        uso = db.get(UsoIA, identificador)
        if uso is None or uso.estado != 'reservado':
            return
        estimativa = {'conciliacao': 'pendente' if usd is None else 'estimado'}
        if usd is not None:
            from decimal import Decimal, ROUND_CEILING
            cambio = str(settings.ia_cambio_brl_usd)
            estimativa.update(custo_provedor_usd=str(usd), cambio_provedor=cambio,
                custo_provedor_micro=int((Decimal(str(usd)) * Decimal(cambio) * 1000000).quantize(Decimal(1), rounding=ROUND_CEILING)))
        uso.contexto = {**(uso.contexto or {}), **estimativa}
        finalizar(db, identificador, unidades or {}, entregue=entregue,
            request_id=request_id, reserva_fracao=settings.ia_reserva_fracao)


def falhar(identificador, unidades=None):
    concluir(identificador, unidades=unidades, entregue=False)


def microrreais(usd):
    """Somente estimativa interna; nunca usada como base da cobrança."""
    from decimal import Decimal, ROUND_CEILING
    return int((Decimal(str(usd)) * Decimal(str(settings.ia_cambio_brl_usd)) *
        (1 + Decimal(str(settings.ia_reserva_fracao))) * 1000000).quantize(Decimal(1), rounding=ROUND_CEILING))
