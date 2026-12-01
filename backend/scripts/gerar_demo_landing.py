"""Regrava as 3 amostras de locução do site (abertura, recado ao ouvinte, chamada da programação) no modelo do plano.

Execute em backend: PYTHONPATH=. .venv/bin/python scripts/gerar_demo_landing.py [--so demo-recado] [--dry-run]

Lê landing-page/design/demo-audio.json (texto, voz e modelo de cada amostra), sintetiza pelo MESMO caminho do produto
(`app.tts.client.sintetizar_audio`, com os ajustes de prosódia do tipo de bloco), grava landing-page/assets/<arquivo>,
atualiza "model" no JSON e a duração mostrada em `data-duration-for` no index.html. Consome créditos da ElevenLabs
(mesma chave do backend/.env; ≈ 0,9 mil caracteres por rodada). Não é consumo de cliente: medição desligada.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
os.environ["IA_MEDICAO_HABILITADA"] = "false"
os.environ["IA_ORCAMENTO_BLOQUEAR"] = "false"
LANDING = RAIZ / "landing-page"
# Tipo de bloco do produto que cada amostra representa (define stability/style/speed em app.tts.client).
TIPO_BLOCO = {"demo-abertura": "abertura", "demo-recado": "chamada_ouvinte", "demo-chamada": "abertura"}


def duracao_segundos(caminho: Path) -> float:
    saida = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(caminho)],
                           capture_output=True, text=True, check=True)
    return float(saida.stdout.strip())


def atualizar_duracao(html: str, ident: str, segundos: float) -> str:
    padrao = rf'(data-duration-for="{ident}">)[^<]*(</span>)'
    novo, n = re.subn(padrao, lambda m: f"{m[1]}{round(segundos)} s{m[2]}", html)
    if n != 1:
        sys.exit(f"data-duration-for={ident} não encontrado em index.html")
    return novo


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--so", action="append", help="id de uma amostra (repetível); padrão: todas")
    ap.add_argument("--dry-run", action="store_true", help="mostra o que seria enviado, sem chamar a ElevenLabs")
    ap.add_argument("--modelo", default=None, help="padrão: settings.plano_modelo_voz")
    a = ap.parse_args(argv)

    from app.config.settings import settings
    from app.tts.client import _preparar_sintese, sintetizar_audio

    modelo = a.modelo or settings.plano_modelo_voz
    caminho_json = LANDING / "design" / "demo-audio.json"
    amostras = json.loads(caminho_json.read_text())
    html_path = LANDING / "index.html"
    html = html_path.read_text()
    total = 0
    for item in amostras:
        if a.so and item["id"] not in a.so:
            continue
        tipo = TIPO_BLOCO[item["id"]]
        _, payload = _preparar_sintese(item["text"], tipo, None, False, None, modelo, "atual", None, item["voice_id"])
        total += len(payload["text"])
        print(f"{item['id']}: {item['voice']} · {modelo} · {tipo} · {len(payload['text'])} caracteres")
        if a.dry_run:
            print("  texto enviado:", payload["text"])
            continue
        audio = sintetizar_audio(item["text"], item["voice_id"], tipo_bloco=tipo, modelo=modelo,
                                 timeout_segundos=90, max_tentativas=3, reutilizar_audio=False)
        destino = LANDING / "assets" / item["file"]
        destino.write_bytes(audio)
        seg = duracao_segundos(destino)
        item["model"] = modelo
        html = atualizar_duracao(html, item["id"], seg)
        print(f"  gravado {destino.relative_to(RAIZ)} ({seg:.1f} s, {len(audio) // 1024} KB)")
    if a.dry_run:
        print(f"dry-run: {total} caracteres, nada gravado")
        return 0
    caminho_json.write_text(json.dumps(amostras, ensure_ascii=False, indent=2) + "\n")
    html_path.write_text(html)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
