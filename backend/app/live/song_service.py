import logging
import re
from collections.abc import Iterator

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config.redis_client import redis_client
from app.live.audio_analysis import obter_cortes, obter_fim_seguro, obter_inicio_vocal, obter_tipo_final
from app.live.music import (
    CotaYouTubeEsgotada, MusicaEncontrada, _sem_acento, buscar_musica, cota_youtube_esgotada,
    eh_instrumental, titulo_ja_tocado, videos_quebrados,
)
from app.models.musica import Musica
from app.live.identidade_musical import corresponde, eh_videoclipe, versao_de_estudio

logger = logging.getLogger("radialista.song_service")

# Tempo max que um processo pode segurar o lock de resolucao (ver _tentar_lock_resolucao) --
# cobre buscar_musica (Search + Videos API, alguns segundos) com folga; se o processo cair
# sem liberar o lock, ele expira sozinho em vez de travar a musica pra sempre.
_TTL_LOCK_RESOLUCAO_SEGUNDOS = 30


def _normalizar(texto: str) -> str:
    """Chave de lookup de Musica -- mesma logica de _titulo_normalizado (app.live.music),
    mas sem descartar termos de versao (titulo/artista da LLM nao carrega "(Official Video)"
    etc), so' precisa que "Jorge & Mateus" e "jorge e mateus" caiam na mesma entrada."""
    texto = _sem_acento(texto.lower()).replace("&", " e ")
    return re.sub(r"[^a-z0-9]+", " ", texto).strip()


def dividir_artista_titulo(texto: str) -> tuple[str, str] | None:
    """Separa 'Artista - Nome da Musica' em (artista, titulo). Usado tanto pra sugestao da LLM
    (formato pedido em _SUGESTAO_MUSICA_SYSTEM_PROMPT, ver app.llm.client) quanto pra entrada de
    musicas_permitidas (texto livre digitado pelo admin no painel -- ver _escolher_query_musica
    em app.live.router) quando o admin ja escreveu nesse mesmo formato. None se o texto nao
    vier assim -- caller cai pro comportamento atual (usa o texto como query livre, sem
    catalogar)."""
    if " - " not in texto:
        return None
    artista, titulo = texto.split(" - ", 1)
    artista, titulo = artista.strip(), titulo.strip()
    if not artista or not titulo:
        return None
    return artista, titulo


def buscar_ou_criar_musica(db: Session, titulo: str, artista: str) -> Musica:
    """Encontra a Musica catalogada pra este titulo+artista, ou cria uma nova sem
    youtube_video_id (resolvido depois, ver resolver_musica_catalogada). Constraint unica em
    (titulo_normalizado, artista_normalizado) e' quem garante nao duplicar -- IntegrityError
    de uma criacao concorrente (duas falas gerando a mesma sugestao ao mesmo tempo) e' tratado
    relendo a linha que venceu a corrida, em vez de propagar o erro."""
    titulo_normalizado = _normalizar(titulo)
    artista_normalizado = _normalizar(artista)

    musica = (
        db.query(Musica)
        .filter_by(titulo_normalizado=titulo_normalizado, artista_normalizado=artista_normalizado)
        .first()
    )
    if musica is not None:
        return musica

    musica = Musica(
        titulo=titulo,
        artista=artista,
        titulo_normalizado=titulo_normalizado,
        artista_normalizado=artista_normalizado,
    )
    db.add(musica)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        musica = (
            db.query(Musica)
            .filter_by(titulo_normalizado=titulo_normalizado, artista_normalizado=artista_normalizado)
            .first()
        )
        if musica is None:
            raise
    return musica


def duracoes_catalogadas(db: Session, faixas: list[tuple[str, str]]) -> list[int | None]:
    """Duração (vídeo resolvido, a partir do início) de cada (artista, titulo) já catalogado, na mesma ordem; None
    quando a faixa não está no catálogo, o vídeo foi esquecido ou não tem duração. Uma consulta só. Não desconta o
    corte do fim (app.live.audio_analysis.obter_fim_seguro, que pode analisar o áudio): é estimativa para escolher, e o
    relógio confere a duração real depois da busca."""
    chaves = [(_normalizar(titulo), _normalizar(artista)) for artista, titulo in faixas]
    if not chaves:
        return []
    linhas = (
        db.query(Musica.titulo_normalizado, Musica.artista_normalizado, Musica.duracao_segundos,
                 Musica.youtube_inicio_segundos)
        .filter(Musica.titulo_normalizado.in_({t for t, _ in chaves}), Musica.duracao_segundos.isnot(None),
                Musica.youtube_video_id.isnot(None))
        .all()
    )
    por_chave = {(t, a): max(0, duracao - (inicio or 0)) for t, a, duracao, inicio in linhas}
    return [por_chave.get(chave) for chave in chaves]


def ficha_valida(musica: Musica) -> dict | None:
    """A ficha de áudio gravada, se ainda descreve o vídeo catalogado (a troca de vídeo a invalida)."""
    ficha = musica.ficha or {}
    return ficha if ficha.get("video_id") == musica.youtube_video_id else None


def _musica_encontrada_do_catalogo(musica: Musica, *, somente_cache: bool = False) -> MusicaEncontrada:
    metadados = musica.youtube_metadados or {}
    ficha = ficha_valida(musica)
    inicio = musica.youtube_inicio_segundos or 0
    if ficha:
        inicio = max(inicio, ficha.get("inicio") or 0)
        inteira = ficha.get("tocar_inteira")
        fim, tipo_final = (None, None) if inteira else (ficha.get("fim"), ficha.get("tipo_final"))
    elif somente_cache:
        cortes = obter_cortes(musica.youtube_video_id, musica.duracao_segundos, somente_cache=True)
        fim, tipo_final = cortes.fim, cortes.tipo_final
    else:
        fim = obter_fim_seguro(musica.youtube_video_id, musica.duracao_segundos)
        tipo_final = obter_tipo_final(musica.youtube_video_id, musica.duracao_segundos)
    inicio_vocal = ficha.get("inicio_vocal") if ficha else None
    if inicio_vocal is None:
        inicio_vocal = obter_inicio_vocal(musica.youtube_video_id, inicio, musica.duracao_segundos,
                                          somente_cache=somente_cache)
    return MusicaEncontrada(
        video_id=musica.youtube_video_id,
        titulo=musica.youtube_titulo or musica.titulo,
        canal=musica.youtube_canal or "",
        inicio_segundos=inicio,
        fim_segundos=fim,
        tipo_final=tipo_final,
        inicio_vocal_segundos=inicio_vocal,
        descricao=metadados.get("descricao", ""),
        tags=metadados.get("tags") or [],
        ano=metadados.get("ano"),
        duracao_segundos=musica.duracao_segundos,
        musica_catalogada_id=musica.id,
    )


def _video_catalogado_valido(musica: Musica, artista: str, titulo: str, somente_estudio: bool,
                            quebrados: set[str]) -> bool:
    titulo_video, canal = musica.youtube_titulo or "", musica.youtube_canal or ""
    return (bool(musica.youtube_video_id) and musica.youtube_video_id not in quebrados
            and not eh_instrumental(f"{titulo_video} {canal}")
            and corresponde(artista, titulo, titulo_video, canal)
            and (not somente_estudio or (versao_de_estudio(titulo_video, titulo) and not eh_videoclipe(titulo_video))))


def videos_catalogados(
    db: Session, faixas: list[tuple[str, str]], evitar_video_ids: set[str], titulos_tocados: set[str],
    bloqueados: list[str] | None,
) -> Iterator[tuple[str, str, MusicaEncontrada]]:
    """Versões de estúdio elegíveis na ordem de `faixas`, sem buscar ou analisar áudio."""
    if not faixas:
        return
    chaves = [(_normalizar(titulo), _normalizar(artista)) for artista, titulo in faixas]
    linhas = db.query(Musica).filter(
        Musica.titulo_normalizado.in_({titulo for titulo, _ in chaves}), Musica.youtube_video_id.isnot(None),
    ).all()
    por_chave = {(m.titulo_normalizado, m.artista_normalizado): m for m in linhas}
    quebrados = videos_quebrados() | evitar_video_ids
    termos_bloqueados = [termo.lower() for termo in bloqueados or ()]
    for (artista, titulo), chave in zip(faixas, chaves):
        musica = por_chave.get(chave)
        if musica is None or not _video_catalogado_valido(musica, artista, titulo, True, quebrados):
            continue
        texto_video = f"{musica.youtube_titulo or ''} {musica.youtube_canal or ''}".lower()
        if any(termo in texto_video for termo in termos_bloqueados) or titulo_ja_tocado(
            musica.youtube_titulo or titulo, titulos_tocados
        ):
            continue
        yield artista, titulo, _musica_encontrada_do_catalogo(musica, somente_cache=True)


def _tentar_lock_resolucao(musica_id: int) -> bool:
    """Lock nao-bloqueante (nunca espera) -- se ocupado, quem perdeu simplesmente desiste da
    resolucao agora (ver resolver_musica_catalogada) em vez de fazer uma 2a busca YouTube em
    paralelo pra' mesma Musica. Perder o lock custa, no pior caso, 1 busca a mais pro caller
    (que cai pro texto livre da sugestao) -- nunca trava nem duplica indefinidamente."""
    return bool(redis_client.set(f"lock:musica_youtube:{musica_id}", "1", nx=True, ex=_TTL_LOCK_RESOLUCAO_SEGUNDOS))


def _liberar_lock_resolucao(musica_id: int) -> None:
    redis_client.delete(f"lock:musica_youtube:{musica_id}")


# Origens cujo titulo+artista ja' vem de um catalogo validado (Spotify) ou de curadoria humana
# (admin) -- risco de a combinacao nao existir de verdade e' baixo. Fora dessas, confianca baixa:
# pedido de ouvinte digitado a mao (erro de digitacao) ou sugestao de texto livre da LLM (pode
# "inventar" uma combinacao artista+musica que nao existe).
_ORIGENS_CONFIANCA_ALTA = {"spotify", "admin"}


def _confianca_da_origem(origem: str) -> str:
    return "alta" if origem in _ORIGENS_CONFIANCA_ALTA else "baixa"


def _persistir_resultado_youtube(db: Session, musica: Musica, resultado: MusicaEncontrada, origem: str) -> None:
    musica.youtube_video_id = resultado.video_id
    musica.youtube_titulo = resultado.titulo
    musica.youtube_canal = resultado.canal
    musica.youtube_inicio_segundos = resultado.inicio_segundos
    musica.duracao_segundos = resultado.duracao_segundos
    musica.youtube_metadados = {
        "descricao": resultado.descricao,
        "tags": resultado.tags,
        "ano": resultado.ano,
    }
    musica.confianca = _confianca_da_origem(origem)
    musica.status = "resolvida"
    db.commit()


def esquecer_video_catalogado(db: Session, video_id: str) -> None:
    """Volta pra "pendente" toda Musica resolvida pra um video que nao toca mais (ver
    marcar_video_quebrado em app.live.music) -- a proxima sugestao dela resolve de novo."""
    for musica in db.query(Musica).filter(Musica.youtube_video_id == video_id).all():
        musica.youtube_video_id = None
        musica.status = "pendente"
    db.commit()


def resolver_musica_catalogada(
    db: Session,
    titulo: str,
    artista: str,
    bloqueados: list[str] | None = None,
    evitar_video_ids: set[str] | None = None,
    titulos_tocados: set[str] | None = None,
    canais_recentes: dict[str, int] | None = None,
    origem: str = "desconhecida",
    somente_estudio: bool = False,
) -> MusicaEncontrada | None:
    """Resolve uma musica sugerida pela LLM (titulo+artista) sem repetir a busca no YouTube se
    ela ja tem vídeo válido no catálogo. A falta de cota interrompe a resolução sem alterar
    o vídeo ou o estado da obra. Devolve None quando a musica catalogada ja tocou recentemente
    (video_id ou titulo normalizado presente no historico -- ver evitar_video_ids/
    titulos_tocados em app.live.music) ou quando a busca no YouTube nao encontra nada; nos
    dois casos o caller (ver _escolher_query_musica em app.live.router) cai pro comportamento
    atual de busca por texto livre.

    origem identifica de onde veio o titulo+artista (ex.: "spotify", "admin", "pedido_publico",
    "llm_texto_livre") -- so' usado pra' gravar o campo confianca da Musica na 1a resolucao (ver
    _confianca_da_origem); nao influencia a busca em si.
    """
    musica_db = buscar_ou_criar_musica(db, titulo, artista)
    evitar_video_ids = evitar_video_ids or set()
    titulos_tocados = titulos_tocados or set()

    if not _video_catalogado_valido(musica_db, artista, titulo, somente_estudio, videos_quebrados()):
        if cota_youtube_esgotada():
            return None
        if not _tentar_lock_resolucao(musica_db.id):
            # outro processo esta' resolvendo esta Musica agora -- desiste em vez de duplicar
            # a busca YouTube; caller cai pro texto livre da sugestao (ver _escolher_query_musica).
            logger.info("song_catalog resolucao_pulada_lock_ocupado musica_id=%s", musica_db.id)
            return None
        try:
            db.refresh(musica_db)  # outro processo pode ter resolvido enquanto esperavamos o lock
            if not _video_catalogado_valido(musica_db, artista, titulo, somente_estudio, videos_quebrados()):
                resultado = buscar_musica(
                    f"{artista} - {titulo}",
                    bloqueados=bloqueados,
                    evitar_video_ids=evitar_video_ids,
                    titulos_tocados=titulos_tocados,
                    canais_recentes=canais_recentes,
                    exigir_cantada=True,
                    exigir_canal_oficial=True,
                    artista_esperado=artista,
                    titulo_esperado=titulo,
                    somente_estudio=somente_estudio,
                    sinalizar_cota=True,
                )
                if resultado is None or not corresponde(artista, titulo, resultado.titulo, resultado.canal) \
                        or (somente_estudio and not versao_de_estudio(resultado.titulo, titulo)):
                    if cota_youtube_esgotada():
                        return None
                    logger.info("song_catalog youtube_resolution_miss musica_id=%s", musica_db.id)
                    musica_db.youtube_video_id = None
                    musica_db.status = "sem_correspondencia"
                    db.commit()
                    return None
                _persistir_resultado_youtube(db, musica_db, resultado, origem)
                resultado.musica_catalogada_id = musica_db.id
                logger.info(
                    "song_catalog youtube_resolution_performed musica_id=%s video_id=%s",
                    musica_db.id, resultado.video_id,
                )
                return resultado
        except CotaYouTubeEsgotada:
            return None
        finally:
            _liberar_lock_resolucao(musica_db.id)

    # youtube_video_id ja existia (de uma chamada anterior, ou acabou de aparecer no refresh
    # acima porque outro processo resolveu enquanto este esperava o lock).
    ja_tocada = titulo_ja_tocado(musica_db.youtube_titulo or musica_db.titulo, titulos_tocados) or titulo_ja_tocado(
        musica_db.titulo, titulos_tocados
    )
    if musica_db.youtube_video_id in evitar_video_ids or ja_tocada:
        logger.info("song_catalog lookup_hit_mas_ja_tocada musica_id=%s", musica_db.id)
        return None
    logger.info("song_catalog lookup_hit musica_id=%s video_id=%s", musica_db.id, musica_db.youtube_video_id)
    return _musica_encontrada_do_catalogo(musica_db)
