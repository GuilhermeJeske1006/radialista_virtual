"""Regras de texto e voice_settings do modelo de voz ElevenLabs v4.

Fica fora de app.tts.client porque app.live.orcamento também precisa de PAUSA_LONGA_RE.
"""

import re

# Tags de direção entre a reticência e a palavra seguinte: quem decide é a palavra, não o colchete.
TAGS_SEGUIDAS = r"(?:\[[^\]]*\]\s*)*"
# Pontuação que fecha: reticência logo antes dela não abre frase nova.
PONTUACAO_FECHAMENTO = "!?.,;:)”»—–"

# Reticência dupla ("......") que vira a pausa longa [pause] no Eleven v4: só quando a fala
# segue com frase nova (maiúscula, número, aspas de abertura). Emendando a mesma frase em
# minúscula, antes de pontuação de fechamento ou no fim do texto ela vira vírgula/some/ponto em
# app.tts.client (docs/benchmarks/2026-11-23-entrega-voz). Aplicada ao texto do roteiro, antes
# da normalização de números e pronúncias. Fica aqui porque app.live.orcamento conta essas
# mesmas pausas na duração estimada e no ritmo medido.
PAUSA_LONGA_RE = re.compile(
    r"\.{4,}(?!\.)(?=\s*" + TAGS_SEGUIDAS + r"[^\s\[a-zà-ÿ" + re.escape(PONTUACAO_FECHAMENTO) + r"])")


# v4 usa Stability e Similarity; Style e Speed não são controles desse modelo.
# https://elevenlabs.io/docs/overview/capabilities/text-to-speech/eleven-v4
def filtrar_voice_settings(valores: dict) -> dict:
    return {k: v for k, v in valores.items() if k in {"stability", "similarity_boost"}}
