"""Classifica o repertório de reserva (década, gênero, origem e idioma) em app/live/dados/classificacao_repertorio.csv.

    PYTHONPATH=. .venv/bin/python scripts/classificar_repertorio.py [--limite 50]

Ano e gênero vêm do catálogo público do iTunes (busca por artista e título, sem chave): vale o ano mais antigo que
aparece em pelo menos dois lançamentos do mesmo artista e título. É o ano do catálogo, não uma certidão: coletânea sem o original
adianta a data, por isso a coluna `conferido` fica vazia até alguém revisar. Origem e idioma saem das listas abaixo.
Energia e papel na sequência dependem de escuta e ficam para preenchimento humano. Retoma de onde parou.
"""
import argparse
import collections
import csv
import json
import pathlib
import sys
import time
import urllib.parse
import urllib.request

ARQUIVO = pathlib.Path(__file__).resolve().parents[1] / "app" / "live" / "dados" / "classificacao_repertorio.csv"
COLUNAS = ("artista", "titulo", "ano", "genero", "origem", "idioma", "energia", "papel", "conferido")
INTERVALO_S = 3.2  # a busca pública aceita cerca de 20 consultas por minuto

NACIONAIS = frozenset("""Tim Maia|Jorge Ben Jor|Lulu Santos|Legião Urbana|Roberto Carlos|Rita Lee|Os Paralamas do Sucesso
Barão Vermelho|Cazuza|Titãs|Kid Abelha|Capital Inicial|Engenheiros do Hawaii|Djavan|Gilberto Gil|Marina Lima|Ritchie|Blitz
Ultraje a Rigor|Raul Seixas|Elis Regina|Skank|Cássia Eller|Zé Ramalho|Roupa Nova|Erasmo Carlos|Plebe Rude|Nenhum de Nós
Biquini Cavadão|Uns e Outros|Metrô|Gang 90|Rádio Táxi|Dr. Silvana|Léo Jaime|Lobão|RPM|Ira!|Camisa de Vênus|Inimigos do Rei
Raimundos|Charlie Brown Jr.|Jota Quest|Cidade Negra|O Rappa|Chico Science & Nação Zumbi|Pato Fu|Los Hermanos
Mamonas Assassinas|Marisa Monte|Adriana Calcanhotto|Zélia Duncan|Paula Toller|Ana Carolina|Vanessa Rangel|Caetano Veloso
Gal Costa|Maria Bethânia|Chico Buarque|Milton Nascimento|Lô Borges|Flávio Venturini|14 Bis|Boca Livre|A Cor do Som
Baby do Brasil|Pepeu Gomes|Moraes Moreira|Novos Baianos|Alceu Valença|Geraldo Azevedo|Elba Ramalho|Fagner|Belchior
Secos & Molhados|Ney Matogrosso|Guilherme Arantes|Fábio Jr.|Joanna|Simone|Dalto|Vinicius Cantuária|Sandra de Sá|Ed Motta
Banda Black Rio|Cassiano|Hyldon|Carlos Dafé|Frenéticas|Lady Zu|Gretchen|Sempre Livre|Yahoo|Patrícia Marx
Claudinho & Buchecha|Natiruts|Paulo Ricardo|Vinny|Penélope|Fernanda Abreu|Daniela Mercury""".replace("\n", "|").split("|"))
OUTRO_IDIOMA = {"Nena": "alemão", "Falco": "alemão", "Gipsy Kings": "espanhol", "Los del Río": "espanhol",
                "Righeira": "espanhol", "Banda Black Rio": "instrumental"}


def idioma(artista: str) -> str:
    return OUTRO_IDIOMA.get(artista, "português" if artista in NACIONAIS else "inglês")


def mais_antigo(resultados: list[dict], artista: str, titulo: str) -> tuple[str, str]:
    from app.live.identidade_musical import normalizar

    alvo_artista, alvo_titulo = normalizar(artista).replace(" ", ""), normalizar(titulo)
    achados = []
    for r in resultados:
        nome, faixa = normalizar(r.get("artistName", "")).replace(" ", ""), r.get("trackName", "")
        # "(Remastered 2011)", "- Single Version" não mudam a obra.
        base = normalizar(faixa.split(" (")[0].split(" - ")[0])
        if nome == alvo_artista and (base == normalizar(titulo.split(" (")[0]) or normalizar(faixa) == alvo_titulo) \
                and r.get("releaseDate"):
            achados.append((r["releaseDate"], r.get("primaryGenreName", "")))
    if not achados:
        return "", ""
    # O catálogo tem datas soltas erradas, quase sempre para trás (Billie Jean "1966"): vale o ano mais antigo que
    # aparece em pelo menos dois lançamentos; sem concordância, só vale se houver um único achado.
    por_ano = collections.Counter(data[:4] for data, _ in achados)
    confirmados = [ano for ano, vezes in por_ano.items() if vezes >= 2] or (list(por_ano) if len(achados) == 1 else [])
    if not confirmados:
        return "", min(achados)[1]
    ano = min(confirmados)
    return ano, min(item for item in achados if item[0].startswith(ano))[1]


def buscar(artista: str, titulo: str) -> list[dict]:
    consulta = urllib.parse.urlencode({"term": f"{artista} {titulo}", "entity": "song", "limit": 50, "country": "BR"})
    with urllib.request.urlopen(f"https://itunes.apple.com/search?{consulta}", timeout=30) as resposta:
        return json.load(resposta)["results"]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limite", type=int, default=0, help="máximo de consultas nesta execução")
    parser.add_argument("--refazer-suspeitas", action="store_true",
                        help="consulta de novo as obras sem ano, antes de 1970 ou depois de 1999 não conferidas")
    args = parser.parse_args()
    from app.live.musical_curado import RESERVA

    feitas = {}
    if ARQUIVO.exists():
        with ARQUIVO.open(encoding="utf-8") as arquivo:
            feitas = {(r["artista"], r["titulo"]): r for r in csv.DictReader(arquivo)}
    if args.refazer_suspeitas:
        feitas = {obra: r for obra, r in feitas.items()
                  if r["conferido"] or (r["ano"] and 1970 <= int(r["ano"]) <= 1999)}
    consultas = 0
    for artista, titulo in RESERVA:
        if (artista, titulo) in feitas:
            continue
        if args.limite and consultas >= args.limite:
            break
        consultas += 1
        try:
            ano, genero = mais_antigo(buscar(artista, titulo), artista, titulo)
        except Exception as erro:  # limite do provedor ou rede: para e retoma depois
            print(f"parei em {artista} - {titulo}: {type(erro).__name__}", file=sys.stderr)
            break
        feitas[(artista, titulo)] = dict(artista=artista, titulo=titulo, ano=ano, genero=genero,
                                         origem="nacional" if artista in NACIONAIS else "internacional",
                                         idioma=idioma(artista), energia="", papel="", conferido="")
        _gravar(feitas, RESERVA)
        time.sleep(INTERVALO_S)
    print(f"{len(feitas)}/{len(RESERVA)} obras classificadas; sem ano: {sum(not r['ano'] for r in feitas.values())}")


def _gravar(feitas: dict, reserva) -> None:
    ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
    with ARQUIVO.open("w", encoding="utf-8", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=COLUNAS, lineterminator="\n")
        escritor.writeheader()
        escritor.writerows(feitas[obra] for obra in reserva if obra in feitas)


if __name__ == "__main__":
    main()
