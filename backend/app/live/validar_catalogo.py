"""Confere o repertório de um programa contra o catálogo antes de ir ao ar (somente leitura, sem rede).

    python -m app.live.validar_catalogo --programa-id 3 [--detalhar 20]

Por obra: vídeo resolvido, duração, identidade e versão de estúdio, vídeo marcado como quebrado, mesmo vídeo em duas
obras, obra duplicada com grafias diferentes e corte/entrada do vocal já analisados. Não resolve nada no YouTube.
"""
import argparse
from collections import defaultdict

from app.config.redis_client import redis_client
from app.db.database import SessionLocal
from app.live.classificacao import chave
from app.live.identidade_musical import corresponde, versao_de_estudio
from app.live.music import videos_quebrados
from app.live.musical_curado import candidatos
from app.models.musica import Musica
from app.models.programa import Programa


def conferir(db, obras: list[tuple[str, str]]) -> dict[str, list[str]]:
    catalogo = {}
    for m in db.query(Musica).all():
        catalogo.setdefault(chave(m.artista, m.titulo), m)
    quebrados = videos_quebrados()
    achados: dict[str, list[str]] = defaultdict(list)
    grafias: dict[tuple, set] = defaultdict(set)
    videos: dict[str, list[str]] = defaultdict(list)
    for artista, titulo in obras:
        rotulo = f"{artista} - {titulo}"
        grafias[chave(artista, titulo)].add(rotulo)
        musica = catalogo.get(chave(artista, titulo))
        if musica is None or not musica.youtube_video_id:
            achados["sem_video"].append(rotulo)
            continue
        video = musica.youtube_video_id
        videos[video].append(rotulo)
        if video in quebrados:
            achados["video_quebrado"].append(rotulo)
        if not musica.duracao_segundos:
            achados["sem_duracao"].append(rotulo)
        if not corresponde(artista, titulo, musica.youtube_titulo or "", musica.youtube_canal or ""):
            achados["identidade_diverge"].append(f"{rotulo} -> {musica.youtube_titulo}")
        elif not versao_de_estudio(musica.youtube_titulo or "", titulo):
            achados["nao_e_estudio"].append(f"{rotulo} -> {musica.youtube_titulo}")
        if not redis_client.exists(f"cache:musica_cortes:{video}"):
            achados["sem_corte_analisado"].append(rotulo)
    achados["obra_duplicada"] = [" | ".join(sorted(g)) for g in grafias.values() if len(g) > 1]
    achados["mesmo_video"] = [" | ".join(r) for r in videos.values() if len(r) > 1]
    return {nome: itens for nome, itens in achados.items() if itens}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--programa-id", type=int, required=True)
    parser.add_argument("--detalhar", type=int, default=10, help="exemplos por tipo de problema")
    args = parser.parse_args()
    with SessionLocal() as db:
        programa = db.get(Programa, args.programa_id)
        if programa is None:
            raise SystemExit("Programa não encontrado")
        obras = candidatos(programa, set(), set())
        achados = conferir(db, obras)
    print(f"{len(obras)} obras no repertório")
    for nome, itens in sorted(achados.items()):
        print(f"\n{nome}: {len(itens)}")
        for item in itens[:args.detalhar]:
            print(f"  {item}")


if __name__ == "__main__":
    main()
