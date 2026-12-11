"""Resultado econômico medido; estimativas de fornecedor não equivalem a faturas conciliadas."""
from app.billing.flex import calcular
from collections import Counter


def resumir(usos):
    usos = list(usos)
    base = sum(u.custo_bruto for u in usos)
    reserva = sum(u.reserva_interna for u in usos)
    receita = sum(u.preco for u in usos)
    conhecidos = [u for u in usos if (u.contexto or {}).get("custo_provedor_micro") is not None]
    estimado = sum(u.contexto["custo_provedor_micro"] for u in conhecidos)
    pendentes = [u.id for u in usos if (u.contexto or {}).get("conciliacao") == "pendente"]
    sem_estimativa = [u.id for u in usos if u not in conhecidos]
    completo = bool(usos) and not sem_estimativa
    return {
        "unidade": "microrreais", "operacoes": len({u.operacao for u in usos}), "chamadas": len(usos),
        "base_comercial": base, "reserva_interna": reserva, "receita": receita,
        "preco_simulado_tarifa": sum(calcular(u.tarifa, u.unidades)[1] for u in usos),
        "custo_provedor_estimado_conhecido": estimado,
        "custo_provedor_estimado_total": estimado if completo else None,
        "custo_absorvido_isencao": sum(u.contexto["custo_provedor_micro"] for u in conhecidos
                                       if u.contexto.get("isenta")),
        "chamadas_pendentes_conciliacao": pendentes, "chamadas_sem_estimativa": sem_estimativa,
        "margem_bruta_estimada": (receita - estimado) / receita if receita and completo else None,
        "margem_apos_reserva_estimada": (receita - estimado - reserva) / receita if receita and completo else None,
        "conciliado_com_fatura_provedor": False,
        "chamadas_por_estado": dict(Counter(getattr(u, "estado", "desconhecido") for u in usos)),
        "custo_provedor_estimado_chamadas_falhas": sum(u.contexto["custo_provedor_micro"] for u in conhecidos
                                                     if getattr(u, "estado", None) == "falha"),
    }
