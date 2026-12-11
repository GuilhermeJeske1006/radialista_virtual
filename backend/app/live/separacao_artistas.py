"""Separação pelo início da reprodução, incluindo a fila já preparada."""
import datetime

from app.live.musical_curado import INTERVALO_ARTISTA_MIN, artista_da_faixa
from app.models.canal_whatsapp import BlocoReproduzido
from app.models.musica_historico import MusicaHistorico


def _utc(valor):
    return valor.replace(tzinfo=datetime.timezone.utc) if valor.tzinfo is None else valor


def artistas_recentes(db, programa_id, instante):
    instante = _utc(instante)
    limite = instante - datetime.timedelta(minutes=INTERVALO_ARTISTA_MIN)
    desde = instante - datetime.timedelta(hours=8)
    blocos = db.query(BlocoReproduzido).filter(BlocoReproduzido.programa_id == programa_id,
        BlocoReproduzido.criado_em >= desde).all()
    artistas, conhecidos = set(), set()
    for bloco in blocos:
        musica, reproducao = bloco.musica or {}, bloco.reproducao or {}
        planejadas = musica.get("planejadas") or []
        conhecidos.update(f.get("video_id") for f in planejadas)
        if bloco.estado == "cancelado":
            continue
        inicio = reproducao.get("inicio_em") or reproducao.get("inicio_previsto")
        try:
            quando = _utc(datetime.datetime.fromisoformat(inicio)) if inicio else _utc(bloco.criado_em)
        except (TypeError, ValueError):
            quando = _utc(bloco.criado_em)
        # A igualdade libera exatamente aos 45 minutos. Reservas futuras também bloqueiam o artista.
        if quando <= limite:
            continue
        executadas = musica.get("executadas") or []
        faixas = executadas if bloco.estado in ("concluido", "falhou", "interrompido") else planejadas
        por_id = {f.get("video_id"): f for f in planejadas}
        for faixa in faixas:
            artista = faixa.get("canal") or por_id.get(faixa.get("video_id"), {}).get("canal", "")
            artistas.add(artista_da_faixa(faixa.get("titulo", ""), artista))
    # Compatibilidade com o histórico anterior ao registro de blocos. Nunca substitui um início conhecido.
    for faixa in db.query(MusicaHistorico).filter(MusicaHistorico.programa_id == programa_id,
            MusicaHistorico.criado_em > limite).all():
        if faixa.video_id not in conhecidos:
            artistas.add(artista_da_faixa(faixa.titulo, faixa.canal))
    return artistas
