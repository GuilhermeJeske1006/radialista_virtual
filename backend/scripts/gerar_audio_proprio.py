"""Gera os áudios próprios do ao vivo, sintetizados aqui (sem amostra nem obra de terceiros):

  frontend-painel/public/audio/assinatura-passagem.mp3  assinatura de ~1,4 s entre duas músicas
  frontend-painel/public/audio/cama-synthwave.mp3       cama instrumental em loop (16 compassos a 100 bpm)

Uso (a partir de backend/, com o .venv e ffmpeg no PATH): python scripts/gerar_audio_proprio.py
A saída é determinística: rodar de novo gera o mesmo som.
"""
import subprocess
from pathlib import Path

import numpy as np

TAXA = 44100
DESTINO = Path(__file__).resolve().parents[2] / "frontend-painel" / "public" / "audio"
BPM = 100
TEMPO = 60 / BPM


def _nota(midi: float) -> float:
    return 440 * 2 ** ((midi - 69) / 12)


def _serra(freq: float, duracao: float, harmonicos: int) -> np.ndarray:
    """Dente de serra por soma de harmônicos: sem aliasing e com o brilho limitado pelo número deles."""
    t = np.arange(int(duracao * TAXA)) / TAXA
    onda = sum(np.sin(2 * np.pi * freq * h * t) / h for h in range(1, harmonicos + 1) if freq * h < TAXA / 2)
    return onda * 0.6


def _envelope(n: int, ataque: float, queda: float) -> np.ndarray:
    t = np.arange(n) / TAXA
    sobe = np.clip(t / ataque, 0, 1)
    desce = np.clip((n / TAXA - t) / queda, 0, 1)
    return sobe * desce


def _somar(destino: np.ndarray, som: np.ndarray, inicio: float) -> None:
    """Soma em círculo: o que passa do fim volta ao começo, então o loop não tem emenda."""
    i = int(inicio * TAXA) % len(destino)
    indices = (i + np.arange(len(som))) % len(destino)
    np.add.at(destino, indices, som)


def cama() -> np.ndarray:
    compasso = 4 * TEMPO
    # Lá menor: Am - F - C - G, um acorde por compasso
    acordes = [(45, (57, 60, 64)), (41, (53, 57, 60)), (48, (55, 60, 64)), (43, (55, 59, 62))]
    saida = np.zeros(int(16 * compasso * TAXA))
    ruido = np.random.default_rng(7)
    for c in range(16):
        base, notas = acordes[c % 4]
        t0 = c * compasso
        # tapete: três vozes levemente desafinadas entre si
        for midi in notas:
            for desvio in (-0.08, 0.08):
                som = _serra(_nota(midi + desvio), compasso + 0.6, 6)
                _somar(saida, som * _envelope(len(som), 0.5, 0.8) * 0.055, t0)
        # baixo em colcheias
        for k in range(8):
            som = _serra(_nota(base - 12 if k % 2 == 0 else base), TEMPO / 2 * 0.9, 8)
            _somar(saida, som * np.exp(-np.arange(len(som)) / TAXA * 7) * 0.22, t0 + k * TEMPO / 2)
        # arpejo em semicolcheias, só na segunda metade do ciclo
        if c % 8 >= 4:
            for k in range(16):
                som = _serra(_nota(notas[k % 3] + 12), TEMPO / 4, 4)
                _somar(saida, som * np.exp(-np.arange(len(som)) / TAXA * 18) * 0.07, t0 + k * TEMPO / 4)
        for b in range(4):
            # bumbo: senoide que desce de tom
            t = np.arange(int(0.25 * TAXA)) / TAXA
            fase = 2 * np.pi * (48 * t + 60 * (1 - np.exp(-t * 30)) / 30)
            _somar(saida, np.sin(fase) * np.exp(-t * 14) * 0.35, t0 + b * TEMPO)
            # chimbal no contratempo
            chiado = np.diff(ruido.standard_normal(int(0.05 * TAXA) + 1))
            _somar(saida, chiado * np.exp(-np.arange(len(chiado)) / TAXA * 90) * 0.03, t0 + (b + 0.5) * TEMPO)
    return saida


def assinatura() -> np.ndarray:
    saida = np.zeros(int(1.4 * TAXA))
    # subida de ar curta que abre o espaço da faixa seguinte
    ruido = np.random.default_rng(11).standard_normal(int(0.45 * TAXA))
    janela = np.convolve(ruido, np.ones(12) / 12, mode="same")
    saida[:len(janela)] += janela * np.linspace(0, 1, len(janela)) ** 3 * 0.5
    # três notas e um acorde que ressoa
    for k, midi in enumerate((69, 76, 81)):
        som = _serra(_nota(midi), 0.22, 5)
        inicio = int((0.36 + k * 0.11) * TAXA)
        saida[inicio:inicio + len(som)] += som * np.exp(-np.arange(len(som)) / TAXA * 12) * 0.4
    for midi in (57, 64, 69, 73):
        som = _serra(_nota(midi), 0.7, 6)
        inicio = len(saida) - len(som)
        saida[inicio:] += som * np.exp(-np.arange(len(som)) / TAXA * 4) * _envelope(len(som), 0.01, 0.25) * 0.18
    return saida


def _gravar(nome: str, som: np.ndarray, pico_db: float) -> None:
    som = np.tanh(som / np.max(np.abs(som)) * 1.4)
    pcm = (som / np.max(np.abs(som)) * 10 ** (pico_db / 20) * 32767).astype("<i2")
    DESTINO.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(TAXA), "-ac", "1", "-i", "pipe:0",
         "-codec:a", "libmp3lame", "-b:a", "128k", str(DESTINO / nome)],
        input=pcm.tobytes(), check=True,
    )


if __name__ == "__main__":
    _gravar("assinatura-passagem.mp3", assinatura(), -3)
    _gravar("cama-synthwave.mp3", cama(), -1)
