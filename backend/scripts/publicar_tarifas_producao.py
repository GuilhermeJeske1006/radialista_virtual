"""Publica no banco atual as tarifas dos modelos em uso (equivalente a POST /billing/admin/tarifas, sem login).

    python scripts/publicar_tarifas_producao.py            # prévia: só lista o que publicaria
    python scripts/publicar_tarifas_producao.py --aplicar  # grava

Valores = tabela de preços do código (`settings.ia_tarifas_*`, câmbio `ia_cambio_brl_usd`, acréscimo de 100 %, ou seja, cobrado = 2 × custo):
são preços de lista, não contrato negociado; a voz da ElevenLabs precisa ser conferida na fatura. Para mudar um valor, publique outra versão
(a de `vigente_desde` mais recente vale; usos anteriores mantêm a tarifa de quando ocorreram). Mesmas validações do endpoint: modelo e unidades
precisam ser os do adaptador e a versão não pode repetir. Só publica o que está em uso: o modelo de texto e a voz do plano único, o classificador
auxiliar, a transcrição e a trilha de vinheta.
"""
import argparse
import sys
from uuid import uuid4

VERSAO = "producao-2026-12"


def _llm(settings, modelo):
    entrada, saida = settings.ia_tarifas_llm[modelo]
    milhao = {"divisor": "1000000"}
    leitura = settings.ia_coef_cache_leitura.get(modelo, 0.1)
    return {"entrada": {"preco": str(entrada), **milhao}, "saida": {"preco": str(saida), **milhao},
            "cache_write": {"preco": str(entrada * 1.25), **milhao}, "cache_read": {"preco": str(entrada * leitura), **milhao},
            "buscas": {"preco": "0.01", "divisor": "1"}}


def tarifas(settings):
    from app.billing.combinacoes import LIMITACAO_V4, MODELOS
    itens = []
    for modelo in dict.fromkeys([settings.plano_modelo_texto, settings.llm_classification_model]):
        descricao = MODELOS.get(modelo, {}).get("descricao") or "Classificações automáticas (tom, tema, músicas e intenção do ouvinte)."
        itens.append(("llm", "anthropic", modelo, _llm(settings, modelo), descricao, "Preço de lista da Anthropic."))
    voz = settings.plano_modelo_voz
    itens.append(("tts", "elevenlabs", voz, {"caracteres": {"preco": str(settings.ia_tarifas_tts[voz]), "divisor": "1000"}},
                  MODELOS.get(voz, {}).get("descricao", "Voz do locutor."), LIMITACAO_V4))
    itens.append(("stt", "elevenlabs", "scribe_v1", {"segundos": {"preco": str(settings.ia_stt_usd_hora), "divisor": "3600"}},
                  "Transcrição de áudios de ouvintes.", "Preço por hora de áudio; confirmar na fatura."))
    if settings.vinheta_trilha_ia_habilitada:
        itens.append(("music", "elevenlabs", settings.elevenlabs_music_model,
                      {"milissegundos": {"preco": str(settings.ia_music_usd_minuto), "divisor": "60000"}},
                      "Trilha instrumental das vinhetas.", "Preço por minuto de trilha; confirmar na fatura."))
    return itens


UNIDADES = {"llm": {"entrada", "saida", "cache_write", "cache_read", "buscas"}, "tts": {"caracteres"},
            "stt": {"segundos"}, "music": {"milissegundos"}}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--aplicar", action="store_true")
    args = parser.parse_args()

    from sqlalchemy import select
    from app.billing.flex import calcular
    from app.config.settings import settings
    from app.db.database import SessionLocal
    from app.models.consumo_flex import TarifaIA, agora

    with SessionLocal() as db:
        for tipo, provedor, modelo, unidades, descricao, limitacoes in tarifas(settings):
            if set(unidades) != UNIDADES[tipo]:
                sys.exit(f"unidades incompatíveis: {tipo} {modelo}")
            tarifa = {"unidades": unidades, "cambio": str(settings.ia_cambio_brl_usd), "acrescimo": "100"}
            calcular(tarifa, {k: 1 for k in unidades})  # mesma checagem do endpoint: cada unidade exige preço e divisor
            if db.scalar(select(TarifaIA.id).where(TarifaIA.tipo == tipo, TarifaIA.modelo == modelo, TarifaIA.versao == VERSAO)):
                print(f"já publicada: {tipo} {modelo} {VERSAO}")
                continue
            vigente = db.scalar(select(TarifaIA.versao).where(TarifaIA.tipo == tipo, TarifaIA.modelo == modelo,
                                                              TarifaIA.vigente_desde <= agora()).limit(1))
            resumo = ", ".join(f"{k}={v['preco']}/{v['divisor']}" for k, v in unidades.items())
            print(f"{'publicando' if args.aplicar else 'publicaria'}: {tipo} {modelo} [{resumo}] "
                  f"câmbio {settings.ia_cambio_brl_usd} acréscimo 100%" + (f" (já havia versão {vigente})" if vigente else ""))
            if args.aplicar:
                db.add(TarifaIA(id=str(uuid4()), tipo=tipo, provedor=provedor, modelo=modelo, versao=VERSAO, unidades=unidades,
                                moeda="USD", cambio=str(settings.ia_cambio_brl_usd), acrescimo="100",
                                descricao=descricao, limitacoes=limitacoes, exemplos=[]))
        if args.aplicar:
            db.commit()


if __name__ == "__main__":
    main()
