"""Relatório de uma edição do programa, a partir de blocos_reproduzidos: o que tocou, o que falhou e o que os critérios
de aceite do plano do Flashback pedem para contar. Somente leitura:

    python -m app.live.relatorio_edicao --programa-id 3 --data 2026-12-02

O custo da mesma janela sai de scripts/custo_log.py --programa 3."""
import argparse
import datetime
import json
from collections import Counter
from zoneinfo import ZoneInfo

from app.db.database import SessionLocal
from app.live import bordoes, classificacao
from app.live.identidade_musical import normalizar
from app.live.musical_curado import INTERVALO_ARTISTA_MIN
from app.live.participacao import NomesParticipacao, mencoes_participacao
from app.models.canal_whatsapp import BlocoReproduzido
from app.models.fila_ao_vivo import FilaAoVivo
from app.models.programa import Programa
from app.models.radio_config import RadioConfig
from app.models.as_run_evento import AsRunEvento

EXPRESSOES_CONTADAS = ("depois", "almoço", "aumenta esse volume")
# metas das passagens, em milissegundos de silêncio antes de o som entrar
META_SILENCIO_MS = {"voz": 300, "musica": 1500}


def _utc(valor: datetime.datetime) -> datetime.datetime:
    return valor if valor.tzinfo else valor.replace(tzinfo=datetime.timezone.utc)


def _instante(texto: str | None) -> datetime.datetime | None:
    return _utc(datetime.datetime.fromisoformat(texto)) if texto else None


def _no_horario(programa, quando: datetime.datetime, timezone: str) -> bool:
    """Dentro do horário do programa, com 15 minutos de folga antes e depois."""
    local = quando.astimezone(ZoneInfo(timezone))
    minuto = local.hour * 60 + local.minute
    inicio = programa.horario_inicio.hour * 60 + programa.horario_inicio.minute
    fim = programa.horario_fim.hour * 60 + programa.horario_fim.minute
    duracao = (fim - inicio) % (24 * 60)
    return (minuto - inicio + 15) % (24 * 60) <= duracao + 30


def relatorio(db, programa, data: datetime.date, timezone: str) -> dict:
    ocorrencia = f"{programa.id}:{data.isoformat()}"
    blocos = db.query(BlocoReproduzido).filter_by(programa_id=programa.id, ocorrencia=ocorrencia) \
        .order_by(BlocoReproduzido.id).all()
    reproducoes = [(b, b.reproducao or {}) for b in blocos]
    # Foi ao ar o que o player começou a tocar; preparo descartado fica só na contagem de estados. Teste feito fora do
    # horário no mesmo dia divide a ocorrência e fica de fora das medidas.
    tocados = [(b, r) for b, r in reproducoes if r.get("inicio_em")]
    no_ar = [(b, r) for b, r in tocados if _no_horario(programa, _instante(r["inicio_em"]), timezone)]
    falas = [b.fala for b, _ in no_ar if b.fala.strip() and b.tipo not in ("vinheta", "patrocinador")]
    comentarios = [b.fala for b, _ in no_ar if b.tipo == "comentario" and b.fala.strip()]
    vinhetas = [b for b, _ in no_ar if b.tipo == "vinheta"]
    eventos = {e.id: e for e in db.query(AsRunEvento).filter_by(programa_id=programa.id).filter(
        AsRunEvento.id.in_([r["as_run_evento_id"] for _, r in no_ar if r.get("as_run_evento_id")])).all()}
    ids_vinhetas = set()
    for b in vinhetas:
        registro = b.reproducao or {}
        evento = eventos.get(registro.get("as_run_evento_id"))
        identificador = registro.get("vinheta_id") or (evento.vinheta_id if evento else None)
        if identificador:
            ids_vinhetas.add(("id", identificador))
        elif b.fala.strip():
            ids_vinhetas.add(("texto", b.fala.strip()))
    inicios = [_instante(r["inicio_em"]) for _, r in no_ar]
    horas = max(1.0, (max(inicios) - min(inicios)).total_seconds() / 3600) if inicios else 1.0

    tentativas = [(b, t) for b, r in no_ar for t in r.get("tentativas") or ()]
    planejadas = {f["video_id"]: f for b, _ in reproducoes for f in (b.musica or {}).get("planejadas") or ()}
    # O painel nem sempre manda o artista da faixa executada: vem da planejada com o mesmo vídeo.
    obras = [(f.get("canal") or planejadas.get(f["video_id"], {}).get("canal", ""), f["titulo"],
              _instante(r.get("inicio_em"))) for b, r in no_ar for f in (b.musica or {}).get("executadas") or ()]

    silencios = [s for _, r in no_ar for s in r.get("silencios") or ()]
    passagens = Counter(t.get("tipo_final") or "sem_medida" for _, t in tentativas if t["resultado"] == "concluida")

    pedidos = db.query(FilaAoVivo).filter_by(programa_id=programa.id).all()
    pedidos = [p for p in pedidos if p.criado_em and _utc(p.criado_em).astimezone(ZoneInfo(timezone)).date() == data]
    nomes = NomesParticipacao(ja_atendidos=tuple(p.nome for p in pedidos if p.nome and p.estado == "executado"))
    sem_pedido = [fala for fala in falas
                  if any(m.regra == "participacao_simulada" for m in mencoes_participacao(fala, nomes))]

    normalizadas = [f" {normalizar(f)} " for f in falas]
    repeticoes = {e: sum(f" {normalizar(e)} " in f for f in normalizadas) for e in EXPRESSOES_CONTADAS}

    separacao = []
    ultima_por_artista: dict[str, datetime.datetime] = {}
    for artista, titulo, quando in obras:
        nome = normalizar(artista).replace(" ", "")
        if not nome or quando is None:
            continue
        anterior = ultima_por_artista.get(nome)
        if anterior and (quando - anterior).total_seconds() < INTERVALO_ARTISTA_MIN * 60:
            separacao.append(f"{artista} - {titulo}: {round((quando - anterior).total_seconds() / 60)} min")
        ultima_por_artista[nome] = quando

    fim = max((_instante(r.get("fim_em")) for _, r in no_ar if r.get("fim_em")), default=None)
    inicio = min(inicios, default=None)
    inicio_programado = datetime.datetime.combine(data, programa.horario_inicio, ZoneInfo(timezone))
    pares = [(a, t) for a, t, _ in obras]
    from app.models.consumo_flex import UsoIA
    from app.billing.relatorio_edicao import resumir
    fim_programado = inicio_programado + datetime.timedelta(days=1) if programa.horario_fim <= programa.horario_inicio else inicio_programado
    fim_programado = fim_programado.replace(hour=programa.horario_fim.hour, minute=programa.horario_fim.minute)
    usos = db.query(UsoIA).filter(UsoIA.account_id == db.get(RadioConfig, programa.radio_config_id).account_id,
        UsoIA.iniciado_em >= inicio_programado - datetime.timedelta(days=1),
        UsoIA.iniciado_em < fim_programado + datetime.timedelta(minutes=15)).all()
    atribuiveis = [u for u in usos if (u.contexto or {}).get("programa_id") == programa.id
                  and ((u.contexto or {}).get("ocorrencia") == ocorrencia
                       or (not (u.contexto or {}).get("ocorrencia")
                           and (u.contexto or {}).get("fase") != "preparacao_compartilhada"
                           and _utc(u.iniciado_em) >= inicio_programado))]
    compartilhados = [u for u in usos if (u.contexto or {}).get("programa_id") == programa.id
                     and (u.contexto or {}).get("fase") == "preparacao_compartilhada"]
    from app.live.musical_curado import formula_abertura
    custos = resumir(atribuiveis)
    custos["base_comercial_por_fala_no_ar"] = round(custos["base_comercial"] / len(falas)) if falas else None
    return {
        "custos": custos,
        "custos_preparacao_compartilhada_na_janela": resumir(compartilhados),
        "falas_por_formula_abertura": dict(Counter(formula_abertura(f) for f in falas)),
        "ocorrencia": ocorrencia,
        "blocos": dict(Counter(b.estado for b in blocos)),
        "fora_do_horario": len(tocados) - len(no_ar),
        "primeiro_inicio_local": inicio.astimezone(ZoneInfo(timezone)).strftime("%H:%M:%S") if inicio else None,
        "atraso_inicio_segundos": max(0, round((inicio - inicio_programado.astimezone(datetime.timezone.utc)).total_seconds())) if inicio else None,
        "falas_no_ar": len(falas),
        "duracao_falas_segundos": round(sum(((_instante(r.get("fim_em")) - _instante(r["inicio_em"])).total_seconds())
            for b, r in no_ar if b.fala.strip() and b.tipo not in ("vinheta", "patrocinador") and r.get("fim_em"))),
        "perguntas_nos_comentarios": sum("?" in f for f in comentarios),
        "comentarios": len(comentarios),
        "chamadas_sem_pedido": sum(b.tipo == "chamada_ouvinte" for b, _ in no_ar) if not pedidos else None,
        "vinhetas_distintas": len(ids_vinhetas),
        "falas_por_hora": round(len(falas) / horas, 1),
        "musicas_executadas": len(obras),
        "falhas_de_faixa": [f"{t['titulo']}: {t.get('motivo') or t['resultado']}" for _, t in tentativas
                            if t["resultado"] == "falhou"],
        "substitutas": sum(1 for _, t in tentativas if t.get("substituta")),
        "blocos_sem_faixa": [b.id for b, r in no_ar if r.get("tentativas")
                             and not any(t.get("iniciou") or t["resultado"] == "concluida" for t in r["tentativas"])],
        "maior_silencio_ms": {antes: max((s["ms"] for s in silencios if s["antes"] == antes), default=None)
                              for antes in META_SILENCIO_MS},
        "silencios_acima_da_meta": {antes: sum(s["antes"] == antes and s["ms"] > meta for s in silencios)
                                    if any(s["antes"] == antes for s in silencios) else None
                                    for antes, meta in META_SILENCIO_MS.items()},
        "blocos_com_telemetria_de_silencio": sum(bool(r.get("silencios")) for _, r in no_ar),
        "passagens_por_tipo_de_final": dict(passagens),
        "camas": sorted({r["cama"] for _, r in no_ar if r.get("cama")}),
        "anuncios_divergentes": [b.id for b, r in no_ar if r.get("anuncio_divergente")],
        "retornos_tardios": [b.id for b, r in no_ar if r.get("tardios")],
        "sem_retorno": [b.id for b, r in no_ar if b.estado == "reproduzindo"],
        "pedidos": len(pedidos),
        "falas_agradecendo_sem_pedido": sem_pedido,
        "repeticoes": repeticoes,
        "limite_por_hora": bordoes.LIMITE_POR_HORA,
        "artista_repetido_cedo": separacao,
        "distribuicao": classificacao.distribuicao(pares),
        "desvios_da_mistura": classificacao.desvios(pares),
        "ultimo_fim_local": fim.astimezone(ZoneInfo(timezone)).strftime("%H:%M:%S") if fim else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--programa-id", type=int, required=True)
    parser.add_argument("--data", type=datetime.date.fromisoformat, required=True)
    args = parser.parse_args()
    with SessionLocal() as db:
        programa = db.get(Programa, args.programa_id)
        if programa is None:
            raise SystemExit("Programa não encontrado")
        timezone = db.get(RadioConfig, programa.radio_config_id).timezone
        print(json.dumps(relatorio(db, programa, args.data, timezone), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
