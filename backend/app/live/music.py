import html
import json
import logging
import random
import re
from dataclasses import dataclass, field

import httpx

from app.config.redis_client import redis_sessao as redis_client  # estado de sessão e cache: falha aberta (F3)
from app.config.settings import settings
from app.live.audio_analysis import obter_fim_seguro, obter_inicio_seguro, obter_inicio_vocal, obter_tipo_final
from app.util.texto import sem_acento as _sem_acento

logger = logging.getLogger("radialista.music")

YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
YOUTUBE_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
CATEGORIA_MUSICA = "10"

# Cota da YouTube Data API e' curta (100 buscas/dia no tier free, cada busca de musica
# gasta 1-2 chamadas aqui) -- cacheia o resultado bruto da API por query, nao o
# MusicaEncontrada final, porque o filtro de bloqueados varia por radio mesmo pra
# uma busca identica. 24h: lista de videos de uma musica praticamente nao muda.
_CACHE_TTL_SEGUNDOS = 24 * 60 * 60

# Duracao de video nao muda -- cache bem mais longo que a busca em si.
_CACHE_TTL_DURACAO_SEGUNDOS = 30 * 24 * 60 * 60

# Duracao MINIMA pra um resultado contar como a faixa inteira -- abaixo disso costuma ser
# trailer/teaser sem a musica completa ou Short/Reel (formato classico de ate 60s). NUNCA
# relaxado (ver duracao_invalida): mesmo no ultimo recurso, video curto demais nao vira musica.
_DURACAO_MIN_SEGUNDOS = 61

# Duracao MAXIMA e' so' PREFERENCIA, nunca bloqueio duro (ver duracao_muito_longa) -- a busca
# ja parte de titulo+artista resolvido (Spotify/catalogo, ver app.live.song_service), entao uma
# faixa legitimamente longa (balada, sertanejo raiz etc.) nao deveria ser descartada de cara so'
# por duracao, so' evitada quando existe alternativa mais curta pro mesmo pedido. Medley/coletanea/
# podcast continuam barrados por titulo (ver TERMOS_COLETANEA/PADRAO_TOP_N abaixo) independente
# de duracao, e o corte por fala/silencio no fim/comeco (obter_fim_seguro/obter_inicio_seguro)
# cobre a reproducao em si.
_DURACAO_MAX_SEGUNDOS = 8 * 60

# Teto ABSOLUTO, esse sim nunca relaxado (ver duracao_invalida) -- diferente do teto acima, que
# so' evita quando ha alternativa mais curta pro MESMO pedido resolvido (titulo+artista). Existe
# pra cobrir a busca SEM pedido especifico (query generica tipo "sucessos musica brasileira", usada
# quando a radio nao tem genero configurado -- ver _buscar_musica_para_bloco): nesse caso o
# YouTube devolve quase so' mix ambiente/"focus music"/"study music" de horas de duracao (mesmo
# problema que buscar_musica_fundo ja tratava pra query "instrumental radio fundo"), entao TODO
# candidato da busca fica acima do teto de preferencia e a relaxacao (respeitar_duracao=False)
# libera geral -- sem esse teto absoluto, esse cenario literalmente colocava um mix de 7h-12h
# pra tocar como se fosse uma musica. 20min cobre com folga qualquer faixa unica legitima (balada
# longa, sertanejo raiz, medley de CTG), sem deixar passar um mix de horas.
_DURACAO_MAX_ABSOLUTA_SEGUNDOS = 20 * 60

# Musica de fundo toca em loop e corta num ponto seguro (ver obter_fim_seguro/fim_segundos),
# entao nao precisa ser faixa unica curta -- ao contrario da busca normal (_DURACAO_MAX_SEGUNDOS),
# aqui um mix ambiente longo e' o resultado ESPERADO: busca por "instrumental radio fundo" no
# YouTube devolve quase so' mix de 1-3h+ (compilacao "radio" e' literalmente isso), entao evitar
# duracao longa aqui zeraria praticamente todo candidato dessa busca especifica.
_DURACAO_MAX_FUNDO_SEGUNDOS = 4 * 60 * 60


# Videos que falharam no player do painel (removido/privado, embed bloqueado pelo dono -- erros
# 100/101/150 do IFrame API -- ou que nunca chegaram a tocar). A busca da API (videoEmbeddable)
# nao garante que o embed funciona de verdade (canal VEVO/"- Topic" bloqueia com frequencia), e o
# video resolvido fica salvo no catalogo (ver Musica.youtube_video_id) -- sem essa lista, a mesma
# faixa quebrada voltava toda vez que a musica fosse sugerida de novo, e o bloco ficava mudo.
_CHAVE_VIDEOS_QUEBRADOS = "youtube:videos_quebrados"
_TTL_VIDEOS_QUEBRADOS_SEGUNDOS = 30 * 24 * 60 * 60


def marcar_video_quebrado(video_id: str) -> None:
    redis_client.sadd(_CHAVE_VIDEOS_QUEBRADOS, video_id)
    redis_client.expire(_CHAVE_VIDEOS_QUEBRADOS, _TTL_VIDEOS_QUEBRADOS_SEGUNDOS)


def videos_quebrados() -> set[str]:
    return set(redis_client.smembers(_CHAVE_VIDEOS_QUEBRADOS))


# Palavras que nao carregam sentido de genero sozinhas -- ignoradas ao extrair as palavras-chave
# de um genero pedido (ver _palavras_chave_genero), pra "chamame e xote" virar ["chamame", "xote"]
# em vez de incluir "e" como palavra-chave exigida.
_PALAVRAS_IGNORADAS_GENERO = {"e", "de", "da", "do", "dos", "das", "musica", "música"}


def _palavras_chave_genero(genero: str) -> list[str]:
    normalizado = _sem_acento(genero.lower())
    palavras = re.split(r"[\s,/]+", normalizado)
    return [p for p in palavras if p and p not in _PALAVRAS_IGNORADAS_GENERO]


@dataclass
class MusicaEncontrada:
    video_id: str
    titulo: str
    canal: str
    inicio_segundos: int = 0
    # Segundo em que cortar antes do fim do video (silencio longo ou fala apos a
    # musica -- ver app/live/audio_analysis.py). None = toca ate o fim do video.
    fim_segundos: int | None = None
    # "fade" = fim_segundos e' o ponto de passagem (o final ainda esta soando e pode ficar sob a voz); "seco"/"coda"
    # = toca ate o fim; None = nao medido.
    tipo_final: str | None = None
    # Segundo (do video) em que o vocal entra, medido pela 1a palavra cantada (ver
    # app/live/audio_analysis.py::obter_inicio_vocal). None = desconhecido/sem vocal -- o locutor fala
    # ANTES da musica. Com valor, a introducao instrumental (inicio_vocal - inicio) pode receber uma
    # fala curta por cima (o "ramp" de radio, decidido no painel, ver lib/falaSobreIntro.ts).
    inicio_vocal_segundos: float | None = None
    # Contexto real do video (descricao/tags/ano, ver _buscar_metadados_musica) -- usado pra
    # dar ao locutor material real pra comentar a musica antes de toca-la (ver
    # resumir_contexto_musica em app.llm.client), em vez de so' saber titulo/canal.
    descricao: str = ""
    tags: list[str] = field(default_factory=list)
    ano: str | None = None
    # Duracao real do video inteiro, em segundos (buscada via YouTube Data API, ver
    # _buscar_duracoes) -- ja era buscada so' pra filtrar candidatos na faixa valida e depois
    # descartada; guardada aqui pra caller (ver MusicaBlocoItem em app.live.router) saber
    # quanto tempo a musica realmente dura, em vez de nao ter dado nenhum.
    duracao_segundos: int | None = None
    # Id da Musica catalogada (ver app.live.song_service) que originou este resultado -- so'
    # preenchido quando a musica veio do catalogo persistente (sugestao da LLM), nao quando
    # buscar_musica e' chamado direto (musica_permitida texto livre, pedido_ouvinte, genero de
    # bloco customizado). Usado so' pra registrar song_id em MusicaHistorico (ver
    # _registrar_historico_persistente em app.live.router); nunca influencia a busca/filtro
    # em si.
    musica_catalogada_id: int | None = None


TERMOS_AO_VIVO = [
    "ao vivo", "live", "live session", "live performance",
    # gravacao amadora em festa/salao/CTG (Centro de Tradicoes Gauchas) -- audio
    # de plateia, baixa qualidade, mesmo quando titulo nao usa "ao vivo"/"live"
    "ctg", "baile", "rodeio", "fandango", "camarim", "plateia",
]

# Titulo com ano solto (ex: "Banda X 1998 (720HD)") quase sempre eh gravacao
# de arquivo/fã feita em evento, nao o audio oficial da musica.
PADRAO_ANO_SOLTO = re.compile(r"(?<!\d)(19|20)\d{2}(?!\d)")

# Resolucoes de webcam/celular antigo -- audio junto costuma ser ruim mesmo
# quando o video em si "roda".
TERMOS_BAIXA_RESOLUCAO = ["240p", "360p", "480p"]

# Videos que falam SOBRE a musica em vez de toca-la -- documentario/curiosidade,
# nao e' a cancao em si, nunca deve ser escolhido em nenhuma camada da busca.
TERMOS_HISTORIA = ["a história de", "a historia de", "por trás da música", "por tras da musica", "curiosidades sobre", "making of", "documentário", "documentario"]

# Cover/karaoke amador feito em casa -- audio ruim/duvidoso mesmo quando a duracao e titulo
# passam nos outros filtros. Nunca relaxado (nem no ultimo recurso): radio profissional nao
# pode tocar isso no lugar da faixa oficial.
TERMOS_QUALIDADE_DUVIDOSA = [
    "cover", "covers", "karaoke", "karaokê", "playback", "caseiro", "amador",
    "gravado em casa", "gravado no quarto", "voz e violão", "voz e violao",
    "só violão", "so violao", "instrumental cover",
]

# Versao sem voz cantada -- no ar so' toca musica cantada (ver exigir_cantada em buscar_musica):
# faixa "so' pra soltar no ar" (instrumental, base de karaoke, beat, lofi, versao so' de piano
# etc.) nao e' musica pro ouvinte. Comparado sem acento (ver eh_instrumental).
TERMOS_INSTRUMENTAL = [
    "instrumental", "karaoke", "playback", "backing track", "sem voz", "sem letra",
    "no vocals", "without vocals", "only music", "type beat", "beat instrumental",
    "base para cantar", "base pra cantar", "lofi", "lo-fi", "lo fi",
    "versao piano", "piano version", "piano cover", "guitar cover", "sax cover",
    "violin cover", "cover violino", "cover saxofone", "orquestrado", "orchestral version",
]


def eh_instrumental(texto: str) -> bool:
    """True quando titulo/canal indicam versao sem voz cantada (ver TERMOS_INSTRUMENTAL)."""
    texto_sem_acento = _sem_acento(texto.lower())
    return any(termo in texto_sem_acento for termo in TERMOS_INSTRUMENTAL)


# Reaction/talent-show: cobre de programa tipo AGT/The Voice comentado por reagente
# ("Grammy Member Reacts", "SMASHES IT!") -- e' a performance embrulhada em comentario/
# hype de terceiro, nao a musica limpa (e o audio de plateia+reacao junto piora ainda mais).
TERMOS_REACAO = [
    "reacts", "reaction", "react to", "reacting to", "judge reacts",
    "agt", "america's got talent", "the voice", "idol", "callback", "audition",
]

# Ranking/coletanea (ex: "O TOP 50 MUDOU MUITO!", "AS MAIS TOCADAS") mistura varios
# artistas/musicas num video so' -- nunca e' a musica pedida sozinha, mesmo quando ela
# aparece no titulo pelo nome.
PADRAO_TOP_N = re.compile(r"top\s*\d+|\btop\b.{0,40}\b(19|20)\d{2}\b")
TERMOS_COLETANEA = [
    "as mais tocadas", "as mais ouvidas", "melhores musicas", "melhores músicas",
    "mega funk", "setlist", "coletanea", "coletânea", "playlist", "sequencia de",
    "sequência de", "só hits", "so hits", "sucessos", "grandes sucessos",
    "sem parar", "non stop", "nonstop", "hora de musica", "hora de música",
    "horas de musica", "horas de música", "musicas para trabalhar", "músicas para trabalhar",
]

# Conteudo educativo/institucional SOBRE musica (tutorial, bastidores de producao,
# entrevista) -- mesma familia de TERMOS_HISTORIA, so' que fala do "como fazer"
# em vez do "como a musica ficou" (ex: "This is how music producers make content...").
TERMOS_CONTEUDO_SOBRE = [
    "how to", "how music", "tutorial", "explained", "breakdown", "masterclass",
    "content for social media", "vlog", "podcast", "interview", "entrevista",
    "behind the scenes", "backstage", "episódio", "episodio", "episode",
]

# Shorts/Reels sao recorte vertical de poucos segundos, nunca a faixa completa --
# a duracao minima (acima) ja bloqueia o formato classico de ate 60s, isso aqui
# pega o que passa dela com o formato ainda marcado no titulo (shorts hoje aceita
# ate 3min). "reel"/"reels" solto fica de fora pra nao confundir com o genero/danca
# irlandes do mesmo nome (ex.: "Irish Reel", "fiddle reel").
PADRAO_SHORTS_REELS = re.compile(r"#shorts?\b|#reels?\b|\bshorts?\b|\(reels?\)|\[reels?\]")

# Trecho entre parenteses/colchetes costuma ser so' o "sotaque" do titulo (Official Video,
# Ao Vivo, Lyrics...), nunca parte do nome da musica -- removido antes de comparar com o
# historico da sessao (ver _titulo_normalizado).
PADRAO_PARENTESES = re.compile(r"[\(\[][^)\]]*[\)\]]")

# Palavras de "versao" que ainda descrevem a MESMA musica (estudio/ao vivo/remix/lyrics...) --
# removidas na normalizacao pra "Artista - Musica (Ao Vivo)" e "Artista - Musica (Official
# Video)" caírem no mesmo titulo normalizado e o historico da sessao barrar a repeticao mesmo
# quando o video_id (e o video em si) e' diferente.
_PADRAO_TERMOS_VERSAO = re.compile(
    r"\b("
    r"official video|official audio|official music video|official lyric video|"
    r"clipe oficial|audio oficial|video oficial|"
    r"lyric video|lyrics|letra|legendado|ao vivo|live|"
    r"remix|remaster|remastered|hd|hq|4k|visualizer|video|audio|clipe"
    r")\b"
)


def _titulo_normalizado(titulo: str) -> str:
    """Chave de comparacao pra detectar a MESMA musica em titulos com "sotaque" diferente
    (ver _PADRAO_TERMOS_VERSAO) -- usada pra nunca repetir uma faixa no mesmo programa, mesmo
    quando o locutor (ou o proprio YouTube) devolve uma versao/video_id diferente dela."""
    texto = _sem_acento(titulo.lower())
    texto = PADRAO_PARENTESES.sub(" ", texto)
    texto = _PADRAO_TERMOS_VERSAO.sub(" ", texto)
    texto = re.sub(r"[^a-z0-9]+", " ", texto)
    return texto.strip()


# Trecho minimo pra contar como "mesma musica" por contencao (ver titulo_ja_tocado) -- abaixo
# disso, titulo curto e generico ("amor", "tu") casaria com musica diferente que so' o contem.
_MIN_CARACTERES_CONTENCAO = 6


def titulo_ja_tocado(titulo: str, titulos_tocados: set[str]) -> bool:
    """True quando `titulo` e' a MESMA musica de algum titulo ja tocado (normalizados, ver
    _titulo_normalizado). Igualdade exata nao basta: a mesma musica chega com "sotaque" de
    artista diferente conforme a origem -- "Evidencias" (citada pelo locutor/Spotify) vs
    "Chitaozinho & Xororo - Evidencias" (titulo do video no YouTube) -- e passava como faixa
    nova, tocando outra versao da mesma musica logo em seguida. Por isso tambem compara por
    contencao de palavras inteiras, nos dois sentidos."""
    normalizado = _titulo_normalizado(titulo)
    if not normalizado:
        return False
    if normalizado in titulos_tocados:
        return True
    alvo = f" {normalizado} "
    for tocado in titulos_tocados:
        if not tocado:
            continue
        menor, maior = sorted((alvo, f" {tocado} "), key=len)
        if len(menor.strip()) >= _MIN_CARACTERES_CONTENCAO and menor in maior:
            return True
    return False


# Canal auto-gerado pelo YouTube pra faixa oficial (sufixo "- Topic") ou canal
# oficial de gravadora (VEVO) -- so' publica audio/clipe oficial da musica, nunca
# reacao/ranking/tutorial. Sinal positivo, prioriza sobre o blocklist abaixo.
def _eh_canal_oficial(canal: str) -> bool:
    canal_lower = canal.lower()
    return canal_lower.endswith("- topic") or "vevo" in canal_lower


# Videoclipe com cena falada, dueto de abertura ou versão estendida passa de longe da duração das outras gravações da
# mesma obra (30/11: Hot Stuff com 6m48s, Girls Just Want to Have Fun com 4m39s). Sem análise de áudio no servidor
# (yt-dlp bloqueado) a duração relativa é o único sinal disponível: o upload atípico só é evitado quando existe
# outra gravação da obra no resultado; nunca é bloqueio duro.
_MARGEM_DURACAO_ATIPICA_S = 25
_MARGEM_DURACAO_ATIPICA_PCT = 0.10


def mediana_de_duracoes(duracoes: list[int]) -> int | None:
    """Mediana de pelo menos 3 durações (com menos, não há consenso sobre a duração normal da obra)."""
    if len(duracoes) < 3:
        return None
    ordenadas = sorted(duracoes)
    return ordenadas[len(ordenadas) // 2]


def duracao_atipica(duracao: int, referencia: int | None) -> bool:
    return referencia is not None and duracao > referencia + max(
        _MARGEM_DURACAO_ATIPICA_S, referencia * _MARGEM_DURACAO_ATIPICA_PCT)


def _prioridade_audio_limpo(titulo: str, canal: str) -> int:
    """Prefere faixa de áudio a videoclipe, preservando a ordem da busca nos empates.

    Um canal Topic normalmente entrega a gravação limpa. Já um ``official music video``
    pode ter cenas faladas no começo, no fim ou no meio, onde corte por silêncio não é
    confiável. A obra/artista continuam sendo validados pelas regras existentes; este
    valor só desempata uploads oficiais da mesma faixa.
    """
    texto = _sem_acento(f"{titulo} {canal}".lower())
    if canal.lower().endswith("- topic"):
        return 0
    if any(termo in texto for termo in ("official audio", "audio oficial", "lyric video", "lyrics", "visualizer")):
        return 1
    if any(termo in texto for termo in ("official music video", "music video", "clipe oficial")):
        return 3
    return 2

# Versao "ao vivo" costuma abrir com fala/banter do artista antes da musica comecar --
# pula alguns segundos fixos pra reduzir chance de comecar no meio da fala.
SEGUNDOS_PULAR_AO_VIVO = 15

_CHAVE_COTA_YOUTUBE = "cb:youtube_quota"


class CotaYouTubeEsgotada(Exception):
    """A busca não pôde ser concluída por falta de cota."""


def _segundos_ate_reset_cota() -> int:
    """A cota diária da YouTube Data API zera à meia-noite de America/Los_Angeles."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    agora = datetime.now(ZoneInfo("America/Los_Angeles"))
    meia_noite = (agora + timedelta(days=1)).replace(hour=0, minute=0, second=5, microsecond=0)
    return max(60, int((meia_noite - agora).total_seconds()))


def cota_youtube_esgotada() -> bool:
    return bool(redis_client.get(_CHAVE_COTA_YOUTUBE))


def _youtube_get(url: str, params: dict):
    """GET na YouTube Data API: chave no header (nunca na URL, que vai para logs) e disjuntor de cota.

    Devolve a resposta ou None quando a cota esgotou/está bloqueada (403/429); levanta httpx.HTTPError
    nos demais erros. Com a cota esgotada, nenhuma chamada sai até o reset diário.
    """
    if cota_youtube_esgotada():
        return None
    resposta = httpx.get(url, params=params, headers={"X-goog-api-key": settings.youtube_api_key}, timeout=8.0)
    if resposta.status_code in (403, 429):
        ttl = _segundos_ate_reset_cota()
        if redis_client.set(_CHAVE_COTA_YOUTUBE, "1", ex=ttl, nx=True):
            logger.warning("Cota da YouTube Data API esgotada (HTTP %s): chamadas pausadas por %ss",
                           resposta.status_code, ttl)
        return None
    resposta.raise_for_status()
    return resposta



def _buscar_itens(query: str) -> list[dict] | None:
    if not settings.youtube_api_key:
        return []

    chave_cache = f"cache:youtube_busca:{query.lower().strip()}"
    em_cache = redis_client.get(chave_cache)
    if em_cache is not None:
        return json.loads(em_cache)

    params = {
        "part": "snippet",
        "q": query,
        "type": "video",
        "videoEmbeddable": "true",
        "videoCategoryId": CATEGORIA_MUSICA,
        "videoDefinition": "high",
        "safeSearch": "strict",
        "maxResults": 5,
    }

    try:
        resposta = _youtube_get(YOUTUBE_SEARCH_URL, params)
    except httpx.HTTPError:
        logger.warning("Falha na busca do YouTube: query=%r", query, exc_info=True)
        return []
    if resposta is None:  # cota esgotada: sem cache, para voltar a tentar após o reset
        return None

    itens = resposta.json().get("items", [])
    for item in itens:  # a API devolve entidades HTML ("Let&#39;s"): normaliza antes de cachear/falar
        snippet = item.get("snippet") or {}
        for campo in ("title", "channelTitle"):
            if isinstance(snippet.get(campo), str):
                snippet[campo] = html.unescape(snippet[campo])
    redis_client.set(chave_cache, json.dumps(itens), ex=_CACHE_TTL_SEGUNDOS)
    return itens


_ISO8601_DURACAO_RE = re.compile(r"^P(?:\d+D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")


def _parse_duracao_iso8601(duracao: str) -> int:
    match = _ISO8601_DURACAO_RE.match(duracao)
    if not match:
        return 0
    horas, minutos, segundos = (int(g) if g else 0 for g in match.groups())
    return horas * 3600 + minutos * 60 + segundos


def _buscar_duracoes(video_ids: list[str]) -> dict[str, int]:
    """Duracao em segundos de cada video_id (so' os que o YouTube conseguir devolver --
    id invalido/removido fica de fora do dict, e o caller trata ausencia como 'desconhecida'
    em vez de bloquear a musica por causa de uma falha de rede ou de cota da API)."""
    duracoes, _ = _buscar_duracoes_e_cota(video_ids)
    return duracoes


def _buscar_duracoes_e_cota(video_ids: list[str]) -> tuple[dict[str, int], bool]:
    """Preserva as durações conhecidas e informa se a cota interrompeu a consulta."""
    if not video_ids or not settings.youtube_api_key:
        return {}, False

    duracoes: dict[str, int] = {}
    faltantes = []
    for video_id in video_ids:
        em_cache = redis_client.get(f"cache:youtube_duracao:{video_id}")
        if em_cache is not None:
            duracoes[video_id] = int(em_cache)
        else:
            faltantes.append(video_id)

    if not faltantes:
        return duracoes, False

    params = {
        "part": "contentDetails",
        "id": ",".join(faltantes),
    }

    try:
        resposta = _youtube_get(YOUTUBE_VIDEOS_URL, params)
    except httpx.HTTPError:
        logger.warning("Falha ao buscar duracoes de videos no YouTube", exc_info=True)
        return duracoes, False
    if resposta is None:
        return duracoes, True

    for item in resposta.json().get("items", []):
        video_id = item["id"]
        segundos = _parse_duracao_iso8601(item["contentDetails"]["duration"])
        duracoes[video_id] = segundos
        redis_client.set(f"cache:youtube_duracao:{video_id}", segundos, ex=_CACHE_TTL_DURACAO_SEGUNDOS)

    return duracoes, False


def _buscar_metadados_musica(video_id: str) -> dict:
    """Descricao, tags e ano de publicacao do video ESCOLHIDO -- contexto real pra injetar no
    prompt antes do locutor falar da musica (ver resumir_contexto_musica em app.llm.client),
    em vez dele so' saber titulo/canal. So busca pro video que ja venceu a escolha (nao pros
    candidatos descartados), pra nao gastar cota da API a toa; video_id nao muda depois de
    publicado, entao o cache e' de longa duracao igual o de duracao.
    """
    if not settings.youtube_api_key:
        return {}

    chave_cache = f"cache:youtube_metadados:{video_id}"
    em_cache = redis_client.get(chave_cache)
    if em_cache is not None:
        return json.loads(em_cache)

    params = {
        "part": "snippet",
        "id": video_id,
    }

    try:
        resposta = _youtube_get(YOUTUBE_VIDEOS_URL, params)
    except httpx.HTTPError:
        logger.warning("Falha ao buscar metadados de video no YouTube: video_id=%r", video_id, exc_info=True)
        return {}
    if resposta is None:
        return {}

    itens = resposta.json().get("items", [])
    if not itens:
        return {}

    snippet = itens[0].get("snippet", {})
    metadados = {
        # descricao pode ser bem longa (varios paragrafos de credito/link) -- trunca pro
        # prompt nao inchar com coisa que o locutor nunca vai citar.
        "descricao": (snippet.get("description") or "").strip()[:500],
        "tags": snippet.get("tags") or [],
        "ano": (snippet.get("publishedAt") or "")[:4] or None,
    }
    redis_client.set(chave_cache, json.dumps(metadados), ex=_CACHE_TTL_DURACAO_SEGUNDOS)
    return metadados


def _preencher_extras(resultado: MusicaEncontrada, duracoes: dict[str, int]) -> MusicaEncontrada:
    resultado.duracao_segundos = duracoes.get(resultado.video_id)
    resultado.fim_segundos = obter_fim_seguro(resultado.video_id, duracoes.get(resultado.video_id))
    resultado.tipo_final = obter_tipo_final(resultado.video_id, duracoes.get(resultado.video_id))
    # max() com o que ja veio da escolha (ex.: SEGUNDOS_PULAR_AO_VIVO) -- a deteccao por
    # silencio e' so' mais um sinal de onde cortar, nunca reduz um corte que a gente ja
    # sabia ser necessario (video "ao vivo" sem pausa detectavel, so' banter continuo).
    resultado.inicio_segundos = max(
        resultado.inicio_segundos, obter_inicio_seguro(resultado.video_id, duracoes.get(resultado.video_id))
    )
    resultado.inicio_vocal_segundos = obter_inicio_vocal(
        resultado.video_id, resultado.inicio_segundos, duracoes.get(resultado.video_id)
    )
    metadados = _buscar_metadados_musica(resultado.video_id)
    resultado.descricao = metadados.get("descricao", "")
    resultado.tags = metadados.get("tags") or []
    resultado.ano = metadados.get("ano")
    return resultado


_LIMITE_PADRAO_POR_CANAL = 2


def buscar_musica(
    query: str,
    genero: str | None = None,
    bloqueados: list[str] | None = None,
    evitar_video_ids: set[str] | None = None,
    titulos_tocados: set[str] | None = None,
    canais_recentes: dict[str, int] | None = None,
    limite_por_canal: int = _LIMITE_PADRAO_POR_CANAL,
    duracao_max_segundos: int = _DURACAO_MAX_SEGUNDOS,
    duracao_absoluta_max_segundos: int | None = _DURACAO_MAX_ABSOLUTA_SEGUNDOS,
    exigir_cantada: bool = False,
    exigir_canal_oficial: bool = False,
    artista_esperado: str | None = None,
    titulo_esperado: str | None = None,
    somente_estudio: bool = False,
    sinalizar_cota: bool = False,
    genero_estrito: bool = False,
    exigir_instrumental: bool = False,
) -> MusicaEncontrada | None:
    """Busca a musica priorizando versao de estudio; se nao achar, cai pra versao ao vivo.

    evitar_video_ids/canais_recentes evitam repetir a mesma faixa ou saturar de um so
    artista num programa (ver _registrar_musica_tocada em app.live.router) -- passados
    pelo caller, que e' quem sabe o que ja tocou nessa sessao. Se o limite por canal
    deixar zero resultado (genero com pouca variedade), a 2a rodada ignora esse limite
    em vez de travar a busca -- so' o video_id exato, o titulo (ver titulos_tocados) e os
    bloqueados continuam valendo.

    titulos_tocados e' o pareceido de evitar_video_ids mas por MUSICA em vez de por video: guarda
    o titulo normalizado (ver _titulo_normalizado) de cada faixa ja tocada no programa, pra um
    reupload/versao diferente da mesma musica (estudio tocado antes, YouTube devolve a versao
    "Ao Vivo" ou "Remix" com video_id novo) nao passar como faixa inedita. Nunca relaxado, mesma
    logica de "nunca repetir" de evitar_video_ids.

    genero (opcional) exige que ao menos uma palavra-chave dele apareca no titulo/canal do
    resultado -- sem isso, a busca do YouTube as vezes deriva pra um genero vizinho (pedir
    "xote" e devolver "chamame", por exemplo, porque o algoritmo de relacionados do YouTube
    mistura generos regionais proximos). So relaxa (aceita qualquer genero) como ultimo
    recurso, mesma logica de "preferencia, nunca bloqueio duro" do limite por canal/duracao.

    exigir_cantada e' BLOQUEIO DURO (nunca relaxa): musica que vai pro ar e' sempre cantada --
    versao instrumental/karaoke/beat/lofi (ver TERMOS_INSTRUMENTAL) e' faixa "so' pra soltar no
    ar", nao musica pro ouvinte. Prefere nao achar nada (caller cai pro proximo fallback) a
    tocar instrumental. False por padrao porque buscar_musica_fundo QUER instrumental (cama
    baixinha enquanto o locutor fala).

    exigir_canal_oficial e' BLOQUEIO DURO (nunca relaxa, ao contrario de todo o resto acima):
    quando True, so' aceita resultado de canal oficial do artista/gravadora (ver
    _eh_canal_oficial -- selo/VEVO ou o "- Topic" auto-gerado pelo YouTube pra faixa oficial),
    nunca cai pra canal de fã/reupload/cover. Usado nos pedidos/sugestoes de UMA musica
    especifica (ver resolver_musica_catalogada em app.live.song_service, e pedido_musica em
    app.live.router) -- musica de fundo (buscar_musica_fundo) e busca generica por genero sem
    faixa especifica continuam sem essa exigencia, risco de audio duvidoso la e' menor (ja
    passa pelo blocklist de qualidade) e exigir canal oficial pra query generica travaria o
    bloco sem musica com frequencia.
    """
    if not settings.youtube_api_key:
        return None

    bloqueados_lower = [b.lower() for b in (bloqueados or [])]
    # uniao (nao mutacao) -- o set do caller e' o historico da sessao, nao pode ganhar os quebrados
    evitar_video_ids = (evitar_video_ids or set()) | videos_quebrados()
    titulos_tocados = titulos_tocados or set()
    canais_recentes = canais_recentes or {}
    palavras_genero = _palavras_chave_genero(genero) if genero else []
    from app.live.identidade_musical import corresponde, versao_de_estudio
    if artista_esperado is None and titulo_esperado is None and " - " in query:
        artista_esperado, titulo_esperado = query.split(" - ", 1)

    def identidade_invalida(titulo: str, canal: str) -> bool:
        return (bool(artista_esperado and titulo_esperado) and not corresponde(
            artista_esperado, titulo_esperado, titulo, canal
        )) or (somente_estudio and not versao_de_estudio(titulo, titulo_esperado))

    def escolher(
        itens: list[dict],
        permitir_ao_vivo: bool,
        respeitar_limite_canal: bool,
        duracoes: dict[str, int],
        respeitar_duracao: bool = True,
        respeitar_genero: bool = True,
    ) -> MusicaEncontrada | None:
        def repetido(canal: str) -> bool:
            return respeitar_limite_canal and canais_recentes.get(canal.lower(), 0) >= limite_por_canal

        def musica_repetida(titulo: str) -> bool:
            return titulo_ja_tocado(titulo, titulos_tocados)

        def vocal_invalido(texto: str) -> bool:
            return (exigir_cantada and eh_instrumental(texto)) or (exigir_instrumental and not eh_instrumental(texto))

        def genero_invalido(texto_sem_acento: str) -> bool:
            if not respeitar_genero or not palavras_genero:
                return False
            return not any(palavra in texto_sem_acento for palavra in palavras_genero)

        def duracao_invalida(video_id: str) -> bool:
            duracao = duracoes.get(video_id)
            # Duracao CONHECIDA abaixo do minimo e' sempre invalida, mesmo no passo relaxado --
            # so' duracao DESCONHECIDA (falha/cota da API de videos.list) e' perdoada como
            # ultimo recurso.
            if duracao is None:
                return respeitar_duracao
            if duracao < _DURACAO_MIN_SEGUNDOS:
                return True
            # Teto ABSOLUTO (ver _DURACAO_MAX_ABSOLUTA_SEGUNDOS acima) -- diferente do teto de
            # preferencia (duracao_muito_longa abaixo), esse aqui NUNCA relaxa: nao importa o
            # quao "ultimo recurso" a busca esteja, um video de horas nao vira musica.
            return duracao_absoluta_max_segundos is not None and duracao > duracao_absoluta_max_segundos

        def duracao_muito_longa(video_id: str) -> bool:
            # Preferencia, nao bloqueio duro (ver comentario de _DURACAO_MAX_SEGUNDOS acima) --
            # so' evita quando ha alternativa mais curta; relaxa junto com respeitar_duracao no
            # ultimo recurso, senao um pedido onde toda gravacao conhecida e' longa (ex.: only
            # versao estendida disponivel) para de tocar musica nenhuma.
            if not respeitar_duracao:
                return False
            duracao = duracoes.get(video_id)
            if duracao is not None and duracao > duracao_max_segundos:
                return True
            return duracao is not None and duracao_atipica(duracao, referencia_de_duracao())

        referencia: list[int | None] = []

        def referencia_de_duracao() -> int | None:
            # Mediana da duração das gravações que passam na identidade da obra neste resultado de busca.
            if not referencia:
                validas = [duracoes[i["id"]["videoId"]] for i in itens
                           if i["id"]["videoId"] in duracoes and duracoes[i["id"]["videoId"]] >= _DURACAO_MIN_SEGUNDOS
                           and not identidade_invalida(i["snippet"]["title"], i["snippet"]["channelTitle"])]
                referencia.append(mediana_de_duracoes(validas))
            return referencia[0]

        # 1a passada: canal oficial (auto-gerado "- Topic" ou VEVO) so' publica
        # faixa em si na maioria dos casos -- pula blocklist de reacao/historia/
        # tutorial, mas NAO pula coletanea/top-n: selo tambem publica playlist/
        # mix inteiro no canal oficial (ex: "Verao Brasil 2026 ... So Hits"),
        # so' respeita bloqueados/repeticao/duracao/coletanea.
        for item in sorted(itens, key=lambda item: _prioridade_audio_limpo(
            item["snippet"]["title"], item["snippet"]["channelTitle"]
        )):
            titulo = item["snippet"]["title"]
            canal = item["snippet"]["channelTitle"]
            video_id = item["id"]["videoId"]
            texto = f"{titulo.lower()} {canal.lower()}"
            if identidade_invalida(titulo, canal):
                continue
            if video_id in evitar_video_ids or repetido(canal) or duracao_invalida(video_id) or duracao_muito_longa(video_id):
                continue
            if musica_repetida(titulo):
                continue
            if genero_invalido(_sem_acento(texto)):
                continue
            if vocal_invalido(texto):
                continue
            if PADRAO_SHORTS_REELS.search(texto):
                continue
            if any(termo in texto for termo in TERMOS_QUALIDADE_DUVIDOSA):
                continue
            if any(termo in texto for termo in TERMOS_COLETANEA) or PADRAO_TOP_N.search(texto):
                continue
            if _eh_canal_oficial(canal) and not any(termo in texto for termo in bloqueados_lower):
                return MusicaEncontrada(video_id=video_id, titulo=titulo, canal=canal, inicio_segundos=0)

        if exigir_canal_oficial:
            # Bloqueio duro: sem canal oficial na 1a passada, desiste (nunca cai pro 2o loop
            # abaixo, que aceita qualquer canal como ultimo recurso).
            return None

        for item in sorted(itens, key=lambda item: _prioridade_audio_limpo(
            item["snippet"]["title"], item["snippet"]["channelTitle"]
        )):
            titulo = item["snippet"]["title"]
            canal = item["snippet"]["channelTitle"]
            video_id = item["id"]["videoId"]
            texto = f"{titulo.lower()} {canal.lower()}"
            if identidade_invalida(titulo, canal):
                continue
            if video_id in evitar_video_ids or repetido(canal) or duracao_invalida(video_id) or duracao_muito_longa(video_id):
                continue
            if musica_repetida(titulo):
                continue
            if genero_invalido(_sem_acento(texto)):
                continue
            if vocal_invalido(texto):
                continue
            if any(termo in texto for termo in bloqueados_lower):
                continue
            if PADRAO_SHORTS_REELS.search(texto):
                continue
            if any(termo in texto for termo in TERMOS_HISTORIA):
                continue
            if any(termo in texto for termo in TERMOS_REACAO):
                continue
            if any(termo in texto for termo in TERMOS_QUALIDADE_DUVIDOSA):
                continue
            if any(termo in texto for termo in TERMOS_COLETANEA) or PADRAO_TOP_N.search(texto):
                continue
            if any(termo in texto for termo in TERMOS_CONTEUDO_SOBRE):
                continue
            if any(termo in texto for termo in TERMOS_BAIXA_RESOLUCAO):
                continue
            eh_ao_vivo = any(termo in texto for termo in TERMOS_AO_VIVO) or PADRAO_ANO_SOLTO.search(texto)
            if eh_ao_vivo and (not permitir_ao_vivo or not _eh_canal_oficial(canal)):
                # ao vivo so' e' aceitavel de canal oficial/grande produtora (selo/VEVO/"- Topic")
                # -- gravacao de show por canal qualquer e' exatamente o audio duvidoso que
                # exigir_cantada/TERMOS_QUALIDADE_DUVIDOSA ja tentam barrar, so' que pelo
                # lado "ao vivo" em vez de "caseiro".
                continue
            inicio = SEGUNDOS_PULAR_AO_VIVO if eh_ao_vivo else 0
            return MusicaEncontrada(video_id=video_id, titulo=titulo, canal=canal, inicio_segundos=inicio)
        return None

    # Economia de cota (100 unidades por search.list): a busca geral só roda se a de estúdio não
    # resolver nenhuma combinação estrita; antes eram 2 buscas por resolução.
    # A mesma chamada de busca, orientada a upload de áudio limpo. Se não houver,
    # a busca geral abaixo continua aceitando a versão de estúdio válida disponível.
    cota_interrompeu_busca = False

    def buscar_itens(consulta: str) -> list[dict]:
        nonlocal cota_interrompeu_busca
        itens = _buscar_itens(consulta)
        cota_interrompeu_busca |= itens is None
        return itens or []

    def buscar_duracoes(itens: list[dict]) -> dict[str, int]:
        nonlocal cota_interrompeu_busca
        ids = [item["id"]["videoId"] for item in itens]
        if not sinalizar_cota:
            return _buscar_duracoes(ids)
        duracoes, sem_cota = _buscar_duracoes_e_cota(ids)
        cota_interrompeu_busca |= sem_cota
        return duracoes

    itens_estudio = buscar_itens(f"{query} official audio")
    duracoes = buscar_duracoes(itens_estudio)
    _geral: list[dict] | None = None

    def obter_itens_geral() -> list[dict]:
        nonlocal _geral
        if _geral is None:
            _geral = buscar_itens(query)
            duracoes.update(buscar_duracoes(_geral))
        return _geral

    # respeitar_genero relaxa primeiro que tudo (loop mais externo): genero pedido e' o sinal
    # mais importante de acerto (ver docstring), so' aceita resultado de genero errado quando
    # nenhuma combinacao de duracao/canal/ao-vivo achou nada dentro do genero pedido.
    # respeitar_duracao relaxa por ultimo, so' quando nenhuma combinacao de canal/ao-vivo
    # deu resultado -- mesma logica de "nao trava a busca" do limite_por_canal: preferencia
    # de qualidade, nunca bloqueio duro (senao um genero onde todo resultado conhecido fica
    # abaixo do minimo ou so' tem versao muito longa disponivel para de tocar musica nenhuma).
    for respeitar_genero in (True, False):
        if (not palavras_genero or genero_estrito) and not respeitar_genero:
            break  # sem genero pedido, relaxar de novo e' repetir a mesma busca a toa.
        for respeitar_duracao in (True, False):
            for respeitar_limite_canal in (True, False):
                resultado = escolher(
                    itens_estudio,
                    permitir_ao_vivo=False,
                    respeitar_limite_canal=respeitar_limite_canal,
                    duracoes=duracoes,
                    respeitar_duracao=respeitar_duracao,
                    respeitar_genero=respeitar_genero,
                )
                if resultado:
                    return _preencher_extras(resultado, duracoes)

                resultado = escolher(
                    obter_itens_geral(),
                    permitir_ao_vivo=False,
                    respeitar_limite_canal=respeitar_limite_canal,
                    duracoes=duracoes,
                    respeitar_duracao=respeitar_duracao,
                    respeitar_genero=respeitar_genero,
                )
                if resultado:
                    return _preencher_extras(resultado, duracoes)

                resultado = escolher(
                    obter_itens_geral(),
                    permitir_ao_vivo=True,
                    respeitar_limite_canal=respeitar_limite_canal,
                    duracoes=duracoes,
                    respeitar_duracao=respeitar_duracao,
                    respeitar_genero=respeitar_genero,
                )
                if resultado:
                    return _preencher_extras(resultado, duracoes)

    if sinalizar_cota and (cota_interrompeu_busca or cota_youtube_esgotada()):
        raise CotaYouTubeEsgotada
    logger.warning("Nenhuma musica encontrada: query=%r genero=%r", query, genero)
    return None


def buscar_musica_fundo(
    generos_musicais: list[str], bloqueados: list[str] | None = None, musica_escolhida: str | None = None,
    flashback: bool = False,
) -> MusicaEncontrada | None:
    """Musica instrumental pra tocar em loop, baixinho, enquanto o locutor fala (sem vazio entre falas).

    musica_escolhida (opcional) e' a faixa especifica que o usuario escolheu pra fundo (ver
    Programa.musica_fundo_escolhida) -- usada como query exata em vez do sorteio por genero.
    """
    if flashback and musica_escolhida and re.search(r"\b(samba|pagode)\b", _sem_acento(musica_escolhida.lower())):
        return None
    if musica_escolhida:
        query = musica_escolhida
    elif flashback:
        query = "80s synthwave instrumental radio bed"
    elif generos_musicais:
        query = f"{random.choice(generos_musicais)} instrumental radio fundo"
    else:
        query = "musica instrumental radio fundo"

    # duracao_absoluta_max_segundos=None: o teto absoluto (ver _DURACAO_MAX_ABSOLUTA_SEGUNDOS)
    # existe pra barrar mix de horas quando o pedido era uma musica normal -- aqui e' o oposto,
    # mix longo e' o resultado ESPERADO (ver docstring de _DURACAO_MAX_FUNDO_SEGUNDOS acima).
    return buscar_musica(
        query,
        genero="synthwave" if flashback and not musica_escolhida else None,
        bloqueados=[*(bloqueados or []), "samba", "pagode"] if flashback else bloqueados,
        duracao_max_segundos=_DURACAO_MAX_FUNDO_SEGUNDOS,
        duracao_absoluta_max_segundos=None,
        genero_estrito=flashback and not musica_escolhida,
        exigir_instrumental=flashback and not musica_escolhida,
    )
