"""Concilia o custo de uma edição a partir dos logs de produção (llm_consumo, tts_consumo e *_pendente).

    ssh ubuntu@VPS "cd /opt/locufy && docker compose logs -t --no-log-prefix --since 2026-12-02T14:55:00Z \
        --until 2026-12-02T17:05:00Z backend" | python scripts/custo_log.py --horas 2 [--programa 3]

Lê stdin. `--horas` é a duração do programa no período (padrão: do primeiro ao último log de consumo). `--programa`
filtra pelas linhas atribuídas a ele (e mostra quanto ficou sem atribuição). Dois valores separados:

- custo do provedor: o USD das linhas (voz: caracteres enviados × `settings.ia_custo_tts`, preço de lista). Os
  créditos do cabeçalho da ElevenLabs aparecem à parte, para conferir com a fatura;
- preço ao cliente: 2 × (LLM + voz pela tarifa publicada, `--tarifa-voz`). Conta isenta paga zero e o custo aparece
  como absorvido.

Chamadas sem unidades devolvidas (timeout, queda) são listadas como pendentes: o total não as inclui.
"""
import argparse
import re
import sys
from collections import defaultdict
from datetime import datetime

LLM = re.compile(r"llm_consumo modelo=(?P<m>\S+) entrada=(?P<i>\d+) saida=(?P<o>\d+) cache_write=(?P<cw>\d+) "
                 r"cache_read=(?P<cr>\d+) usd=(?P<usd>[\d.]+)")
TTS = re.compile(r"tts_consumo modelo=(?P<m>\S+) caracteres=(?P<c>[\d.]+) usd=(?P<usd>[\d.]+)")
PENDENTE = re.compile(r"(?P<tipo>llm|tts)_pendente modelo=(?P<m>\S+).*?motivo=(?P<motivo>\S+)")
CAMPO = re.compile(r"\b(programa|funcionalidade|isenta|creditos_cabecalho)=(\S+)")
HORA = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})")

MENSALIDADE_BRL = 0.0  # plano sem mensalidade desde 01/12/2026: receita = só o uso de IA
ACRESCIMO = 2.0  # cobrado = 2 × custo da tarifa
TAXAS = 0.10
RESERVA = 0.15
BASE_OPERACIONAL_BRL = 52.0
TARIFA_VOZ_USD_MIL = 0.10  # tarifa publicada do eleven_v4 (base do preço ao cliente)


def ler(linhas, programa: str | None = None, extras: dict | None = None):
    """(llm, tts, instantes). `extras` recebe pendentes, linhas sem atribuição, isentas e créditos do cabeçalho."""
    llm = defaultdict(lambda: dict(chamadas=0, entrada=0, saida=0, cache_write=0, cache_read=0, usd=0.0))
    tts = defaultdict(lambda: dict(chamadas=0, caracteres=0.0, usd=0.0))
    extras = extras if extras is not None else {}
    extras.update(pendentes=[], sem_programa=0.0, isentas=0, linhas=0, creditos_voz=0.0)
    horas = []
    for linha in linhas:
        consumo, voz, pendente = LLM.search(linha), TTS.search(linha), PENDENTE.search(linha)
        if not (consumo or voz or pendente):
            continue
        campos = dict(CAMPO.findall(linha))
        if programa is not None and campos.get("programa") != programa:
            if consumo or voz:
                if campos.get("programa") in (None, "-"):
                    extras["sem_programa"] += float((consumo or voz)["usd"])
            continue
        if pendente:
            extras["pendentes"].append((pendente["tipo"], pendente["m"], pendente["motivo"]))
        else:
            extras["linhas"] += 1
            extras["isentas"] += campos.get("isenta") == "1"
        if consumo:
            d = llm[consumo["m"]]
            d["chamadas"] += 1
            for campo, grupo in (("entrada", "i"), ("saida", "o"), ("cache_write", "cw"), ("cache_read", "cr")):
                d[campo] += int(consumo[grupo])
            d["usd"] += float(consumo["usd"])
        elif voz:
            d = tts[voz["m"]]
            d["chamadas"] += 1
            d["caracteres"] += float(voz["c"])
            d["usd"] += float(voz["usd"])
            creditos = campos.get("creditos_cabecalho", "-")
            extras["creditos_voz"] += float(creditos) if creditos != "-" else 0
        if t := HORA.match(linha):
            horas.append(datetime.fromisoformat(t[1]))
    return llm, tts, horas


def margem(custo_hora_brl: float, horas_mes: float, preco_hora_brl: float | None = None) -> dict:
    """`preco_hora_brl` é o cobrado por hora; sem ele, 2 × custo (tarifa igual ao custo)."""
    custo = custo_hora_brl * horas_mes
    cobrado_hora = ACRESCIMO * custo_hora_brl if preco_hora_brl is None else preco_hora_brl
    receita = MENSALIDADE_BRL + cobrado_hora * horas_mes
    sobra = receita * (1 - TAXAS) - (1 + RESERVA) * custo - BASE_OPERACIONAL_BRL
    return {"custo_mes": custo, "receita": receita, "sobra": sobra, "margem": sobra / receita if receita else 0.0,
            "cobrado_hora": cobrado_hora}


def main(argv=None, entrada=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--horas", type=float, default=None, help="duração do programa no período, em horas")
    ap.add_argument("--programa", default=None, help="id do programa para filtrar as linhas atribuídas")
    ap.add_argument("--tarifa-voz", type=float, default=TARIFA_VOZ_USD_MIL, help="USD por mil caracteres cobrados do cliente")
    ap.add_argument("--cambio", type=float, default=5.5)
    ap.add_argument("--dias-mes", type=int, default=22)
    ap.add_argument("--horas-dia", type=float, default=2.0)
    a = ap.parse_args(argv)
    extras: dict = {}
    llm, tts, instantes = ler(entrada if entrada is not None else sys.stdin, a.programa, extras)
    if not llm and not tts:
        print("Nenhum llm_consumo/tts_consumo no período.")
        return 1
    horas = a.horas or max((max(instantes) - min(instantes)).total_seconds() / 3600, 1 / 60)
    print(f"Período: {horas:.2f} h de programa\n")
    total_llm = sum(d["usd"] for d in llm.values())
    total_tts = sum(d["usd"] for d in tts.values())
    print("LLM")
    for modelo, d in sorted(llm.items(), key=lambda kv: -kv[1]["usd"]):
        med = d["entrada"] / d["chamadas"]
        print(f"  {modelo:22s} {d['chamadas']:4d} chamadas  entrada média {med:7.0f}  saída {d['saida']:6d}  "
              f"cache escrita {d['cache_write']:7d}  leitura {d['cache_read']:7d}  US$ {d['usd']:.3f}  "
              f"(US$ {d['usd'] / horas:.2f}/h)")
    print("Voz")
    for modelo, d in tts.items():
        print(f"  {modelo:22s} {d['chamadas']:4d} sínteses  {d['caracteres']:7.0f} caracteres  US$ {d['usd']:.3f}  "
              f"({d['caracteres'] / horas:.0f} caracteres/h)")
    if extras["creditos_voz"]:
        print(f"  créditos informados pelo provedor (cabeçalho, não entram no USD): {extras['creditos_voz']:.0f}")
    total = total_llm + total_tts
    por_hora = total / horas
    print(f"\nCusto do provedor: US$ {total:.4f} na janela (R$ {total * a.cambio:.2f})")
    print(f"Custo por hora de programa: US$ {por_hora:.2f}  (LLM {total_llm / horas:.2f} + voz {total_tts / horas:.2f})")
    lidas = sum(d["cache_read"] for d in llm.values())
    escritas = sum(d["cache_write"] for d in llm.values())
    ent = sum(d["entrada"] for d in llm.values())
    if lidas or escritas:
        print(f"Cache de prompt: {100 * lidas / max(lidas + escritas + ent, 1):.0f}% dos tokens de entrada lidos do cache")

    base_preco = total_llm + sum(d["caracteres"] for d in tts.values()) / 1000 * a.tarifa_voz
    preco_hora = ACRESCIMO * base_preco / horas * a.cambio
    isenta = extras["linhas"] > 0 and extras["isentas"] == extras["linhas"]
    if isenta:
        print(f"Conta isenta: cobrança R$ 0,00; custo absorvido R$ {total * a.cambio:.2f}")
    print(f"Preço para conta pagante (2 × tarifa publicada, voz a US$ {a.tarifa_voz:.2f}/mil): R$ {preco_hora:.2f}/h")

    if extras["pendentes"]:
        resumo = defaultdict(int)
        for item in extras["pendentes"]:
            resumo[item] += 1
        print(f"\nPendentes sem unidades ({len(extras['pendentes'])}, fora do total):")
        for (tipo, modelo, motivo), quantos in sorted(resumo.items()):
            print(f"  {tipo} {modelo} {motivo}: {quantos}")
    if a.programa is not None and extras["sem_programa"]:
        print(f"Consumo sem programa atribuído no período (fora do total): US$ {extras['sem_programa']:.4f}")

    m = margem(por_hora * a.cambio, a.dias_mes * a.horas_dia, preco_hora)
    print(f"\nMensal ({a.dias_mes} dias × {a.horas_dia:g} h): custo R$ {m['custo_mes']:.0f}, cliente paga R$ {m['receita']:.0f} "
          f"(só uso de IA, sem mensalidade), sobra R$ {m['sobra']:.0f}, margem {100 * m['margem']:.0f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
