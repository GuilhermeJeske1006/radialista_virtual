"""Calcula, FORA do servidor, a ficha de áudio das faixas do catálogo: início, ponto de saída e tipo do final.

Por quê: o yt-dlp do VPS é bloqueado pelo YouTube ("Sign in to confirm you're not a bot"), então em produção
`app.live.audio_analysis.obter_cortes` não roda e toda faixa toca inteira. Num computador com IP residencial a mesma
análise funciona. A saída (uma ficha JSON por linha) é gravada no banco por `app.live.importar_fichas`, sem validade
(o cache Redis usado antes vencia em 30 dias).

Uso (a partir de backend/, com o .venv):
  1) lista de faixas (video_id e duração, separados por tab):
       ssh ubuntu@HOST "cd /opt/locufy && docker compose exec -T postgres sh -c \
         'psql -U \\$POSTGRES_USER -d radialista -A -F \"\\t\" -t -c \
          \"select youtube_video_id, duracao_segundos from musicas \
            where youtube_video_id is not null and duracao_segundos > 20\"'" > faixas.tsv
  2) PYTHONPATH=. .venv/bin/python scripts/precalcular_cortes_catalogo.py faixas.tsv >> fichas.jsonl
  3) ssh ubuntu@HOST "cd /opt/locufy && docker compose exec -T backend python -m app.live.importar_fichas" < fichas.jsonl

Só imprime; nunca escreve em produção. Faixa cuja análise falha fica de fora e pode ser tentada de novo.
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor

import yt_dlp

from app.live import audio_analysis


def _url_audio_local(video_id: str) -> str | None:
    """Mesma extração do servidor, mas tentando o cliente padrão do yt-dlp e depois os outros: num IP residencial um
    deles costuma entregar o formato de áudio."""
    for cliente in (None, ["android"], ["ios"]):
        opcoes = {"format": "bestaudio/best", "quiet": True, "no_warnings": True, "noplaylist": True,
                  "socket_timeout": 15, "logger": _Mudo()}
        if cliente:
            opcoes["extractor_args"] = {"youtube": {"player_client": cliente}}
        try:
            with yt_dlp.YoutubeDL(opcoes) as ydl:
                url = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False).get("url")
            if url:
                return url
        except Exception:
            continue
    return None


class _Mudo:
    def debug(self, *_):
        pass

    warning = error = debug


def ficha(linha: str) -> dict | None:
    partes = linha.strip().split("\t")
    if len(partes) < 2 or not partes[0] or not partes[1].isdigit():
        return None
    video_id, duracao = partes[0], int(partes[1])
    cortes = audio_analysis._analisar(video_id, duracao)
    if cortes is None:
        print(f"# sem análise: {video_id}", file=sys.stderr)
        return None
    return {"video_id": video_id, "duracao": duracao, "inicio": cortes.inicio, "fim": cortes.fim,
            "tipo_final": cortes.tipo_final}


def main(caminho: str) -> None:
    # fora do ar não há pressa: o download direto às vezes passa dos 25 s do servidor
    audio_analysis._url_audio_direta = _url_audio_local
    audio_analysis._TIMEOUT_FFMPEG_SEGUNDOS = 180
    with open(caminho, encoding="utf-8") as arquivo, ThreadPoolExecutor(max_workers=4) as executor:
        for resultado in executor.map(ficha, arquivo.readlines()):
            if resultado:
                print(json.dumps(resultado), flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
