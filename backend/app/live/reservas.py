"""Reserva de faixas preparadas.

A faixa escolhida entra no histórico (MusicaHistorico e sessão no Redis) já no preparo, o que a reserva: os
próximos blocos não a repetem enquanto ela está na fila. Quando o bloco é descartado, expira ou termina sem que
a faixa tenha começado, a reserva é desfeita e a obra volta a concorrer; a rotação fica só com o que o player
pôs no ar. O que foi planejado continua registrado em blocos_reproduzidos.
"""
from app.config.redis_client import redis_client
from app.live.music import _titulo_normalizado
from app.models.musica_historico import MusicaHistorico


def liberar_faixas(db, bloco, video_ids=None) -> list[str]:
    """Desfaz a reserva das faixas planejadas do bloco (todas, ou só `video_ids`). Devolve os video_id liberados.
    Quem chama faz o commit. Idempotente: faixa já liberada não é tocada de novo."""
    musica = dict(bloco.musica or {})
    ja_liberadas = set(musica.get("liberadas") or ())
    liberadas = []
    for faixa in musica.get("planejadas") or ():
        video_id = faixa.get("video_id")
        if not video_id or video_id in ja_liberadas or (video_ids is not None and video_id not in video_ids):
            continue
        # A reserva é a linha mais recente da faixa gravada até a criação do bloco.
        linha = (db.query(MusicaHistorico)
                 .filter(MusicaHistorico.programa_id == bloco.programa_id, MusicaHistorico.video_id == video_id,
                         MusicaHistorico.criado_em <= bloco.criado_em)
                 .order_by(MusicaHistorico.criado_em.desc(), MusicaHistorico.id.desc()).first())
        if linha is None:
            continue
        titulo, canal = linha.titulo, linha.canal
        db.delete(linha)
        db.flush()
        liberadas.append(video_id)
        if db.query(MusicaHistorico.id).filter(
                MusicaHistorico.programa_id == bloco.programa_id, MusicaHistorico.video_id == video_id,
                MusicaHistorico.criado_em > bloco.criado_em).first() is None:
            _esquecer_na_sessao(bloco.programa_id, video_id, titulo, canal)
    if liberadas:
        musica["liberadas"] = sorted(ja_liberadas | set(liberadas))
        bloco.musica = musica
    return liberadas


def _esquecer_na_sessao(programa_id: int, video_id: str, titulo: str, canal: str) -> None:
    redis_client.srem(f"musicas_tocadas:ids:{programa_id}", video_id)
    redis_client.srem(f"musicas_tocadas:titulos:{programa_id}", _titulo_normalizado(titulo))
    chave = f"musicas_tocadas:canais:{programa_id}"
    if redis_client.hincrby(chave, canal.lower(), -1) <= 0:
        redis_client.hdel(chave, canal.lower())
