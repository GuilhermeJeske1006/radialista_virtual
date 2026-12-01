"""Pré-calcula os cortes (início/fim seguros) das faixas do catálogo FORA do servidor.

Por quê: o yt-dlp do VPS da OVH é bloqueado pelo YouTube ("Sign in to confirm you're not a bot"), então em produção
`app.live.audio_analysis.obter_cortes` nunca roda e toda faixa toca inteira, com introdução falada/clipe e cauda longa
(30/11/2026). Num computador com IP residencial o yt-dlp funciona; este script faz a mesma análise lá e gera os comandos
Redis que preenchem o cache que o servidor já lê (`cache:musica_cortes:<video_id>`, 30 dias).

Uso (a partir de backend/, com o .venv):
  1) lista de faixas do catálogo (video_id e duração), pelo túnel do banco ou por ssh:
       ssh ubuntu@HOST "cd /opt/locufy && docker compose exec -T postgres sh -c \
         'psql -U \\$POSTGRES_USER -d radialista -A -F \"\\t\" -t -c \
          \"select youtube_video_id, duracao_segundos from musicas where status = 1 and duracao_segundos > 20\"'" > faixas.tsv
     (ajuste o filtro de status ao que o catálogo usa)
  2) PYTHONPATH=. .venv/bin/python scripts/precalcular_cortes_catalogo.py faixas.tsv > cortes.redis
  3) ssh ubuntu@HOST "cd /opt/locufy && docker compose exec -T redis redis-cli" < cortes.redis

Só imprime comandos; nunca escreve em produção. Faixa cuja análise falha é ignorada (o servidor tenta sozinho depois).
"""
import json
import sys

from app.live.audio_analysis import _CACHE_TTL_SEGUNDOS, _analisar


def linhas_redis(linhas) -> list[str]:
    comandos = []
    for linha in linhas:
        partes = linha.strip().split("\t")
        if len(partes) < 2 or not partes[0] or not partes[1].isdigit():
            continue
        video_id, duracao = partes[0], int(partes[1])
        cortes = _analisar(video_id, duracao)
        if cortes is None:
            print(f"# sem análise: {video_id}", file=sys.stderr)
            continue
        valor = json.dumps({"inicio": cortes.inicio, "fim": cortes.fim})
        comandos.append(f"SET cache:musica_cortes:{video_id} '{valor}' EX {_CACHE_TTL_SEGUNDOS}")
        print(f"# {video_id}: início {cortes.inicio}s, fim {cortes.fim}", file=sys.stderr)
    return comandos


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with open(sys.argv[1], encoding="utf-8") as arquivo:
        for comando in linhas_redis(arquivo):
            print(comando)
