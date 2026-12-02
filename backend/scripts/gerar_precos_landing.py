"""Gera os preços da landing (config.js e blocos marcados do index.html) a partir do mesmo cálculo do painel.

    PYTHONPATH=. .venv/bin/python scripts/gerar_precos_landing.py [--conferir]

Usa as tarifas de referência de settings (câmbio, acréscimo de 100 %), o plano único e os perfis de programa de
app.billing.combinacoes. `--conferir` não grava: sai com código 1 se algum arquivo estaria diferente (usado em teste).
"""
import argparse
import pathlib
import re
import sys
from decimal import Decimal

from app.billing import combinacoes as c
from app.billing.flex import MICRO, calcular
from app.config.settings import settings

RAIZ = pathlib.Path(__file__).resolve().parents[2] / "landing-page"


def _tarifa(unidades):
    return {"unidades": unidades, "cambio": str(settings.ia_cambio_brl_usd), "acrescimo": "100"}


def _llm(modelo):
    entrada, saida = settings.ia_tarifas_llm[modelo]
    milhao = {"divisor": "1000000"}
    return _tarifa({"entrada": {"preco": str(entrada), **milhao}, "saida": {"preco": str(saida), **milhao}})


def tarifas():
    voz = settings.ia_tarifas_tts[settings.plano_modelo_voz]
    return {"texto": _llm(settings.plano_modelo_texto), "classificacao": _llm(settings.llm_classification_model),
            "voz": _tarifa({"caracteres": {"preco": str(voz), "divisor": "1000"}})}


def _reais(micro):
    return round(float(Decimal(micro) / MICRO), 2)


def precos():
    t = tarifas()
    perfis = [{"id": p.id, "nome": p.nome, "descricao": p.descricao, "minutos": p.minutos_fala,
               "por_hora": _reais(sum(c._componentes_hora(t, p).values()))} for p in c.PERFIS]
    msg = (calcular(t["texto"], {"entrada": c.WHATSAPP_RESPOSTA[0], "saida": c.WHATSAPP_RESPOSTA[1]})[1]
           + calcular(t["classificacao"], {"entrada": c.WHATSAPP_CLASSIFICACAO[0], "saida": c.WHATSAPP_CLASSIFICACAO[1]})[1])
    return {"perfis": perfis, "por_mensagem": _reais(msg)}


def moeda(v):
    return f"R$&nbsp;{v:.2f}".replace(".", ",")


def moeda_js(v):
    return f"{v:.2f}"


def config_js(p):
    linhas = ",\n".join(
        f"    {{ id: '{x['id']}', nome: '{x['nome']}', descricao: '{x['descricao']}', minutos: {x['minutos']:g}, "
        f"porHora: {moeda_js(x['por_hora'])} }}" for x in p["perfis"])
    return f"""// Contato comercial e destino do painel da landing.
window.LOCUFY_CONFIG = {{ appUrl: 'https://app.locufybr.com', whatsappNumber: '5547991268815', eventsUrl: 'https://app.locufybr.com/api/funnel/events' }};

// GERADO por backend/scripts/gerar_precos_landing.py: não edite os números à mão.
// Plano único (Locufy Flex): o cliente não escolhe modelo. O preço por hora depende do tipo de programa, porque
// programa com mais conversa tem mais fala. Base: simulação de 1 h com LLM real ({settings.plano_modelo_texto} + voz
// {settings.plano_modelo_voz}), tarifas de referência, câmbio R$ {settings.ia_cambio_brl_usd:.2f}, fator 2× e sem cache
// de prompt (pior caso). Ver docs/analises/2026-12-01-custo-por-tipo-de-programa.md.
// porMensagem: mensagem de ouvinte no WhatsApp, pior caso (classificação + resposta gerada), medido em 10 mensagens reais.
window.LOCUFY_PRECOS = {{
  plano: {{ nome: 'Locufy', texto: 'Claude Sonnet 5.5', voz: 'ElevenLabs v4' }},
  porMensagem: {moeda_js(p['por_mensagem'])},
  perfis: [
{linhas},
  ],
}};
"""


def tabela_html(p):
    linhas = []
    for x in p["perfis"]:
        minutos = f"{x['minutos']:g}".replace(".", ",")
        linhas.append(
            f'          <tr><th scope="row">{x["nome"]}<small>{x["descricao"]}</small></th>'
            f'<td>≈&nbsp;{minutos}&nbsp;min</td><td>≈&nbsp;{moeda(x["por_hora"])}</td></tr>')
    return "\n".join(linhas)


def aplicar_html(html, p):
    menor = min(x["por_hora"] for x in p["perfis"])
    maior = max(x["por_hora"] for x in p["perfis"])
    blocos = {"tabela": tabela_html(p), "min": moeda(menor), "max": moeda(maior)}
    for nome, valor in blocos.items():
        html, n = re.subn(rf"(<!--preco:{nome}-->)(.*?)(<!--/preco:{nome}-->)", lambda m: m[1] + valor + m[3], html, flags=re.S)
        if n == 0:
            sys.exit(f"marcador preco:{nome} não encontrado em index.html")
    return html


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--conferir", action="store_true")
    args = parser.parse_args()
    p = precos()
    destino = {RAIZ / "config.js": config_js(p)}
    html = (RAIZ / "index.html").read_text()
    destino[RAIZ / "index.html"] = aplicar_html(html, p)
    diferentes = [caminho.name for caminho, texto in destino.items() if caminho.read_text() != texto]
    if args.conferir:
        if diferentes:
            print("desatualizados:", ", ".join(diferentes))
            sys.exit(1)
        return
    for caminho, texto in destino.items():
        caminho.write_text(texto)
    for x in p["perfis"]:
        print(f"{x['nome']}: R$ {x['por_hora']:.2f}/h")
    print(f"WhatsApp: R$ {p['por_mensagem']:.2f} por resposta")


if __name__ == "__main__":
    main()
