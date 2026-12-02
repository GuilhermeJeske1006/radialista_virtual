"""O classificador do WhatsApp aceita o JSON cercado por ```json ... ``` (o Haiku faz isso)."""
from app.whatsapp import atendimento


def test_interpretar_aceita_json_com_cerca_de_markdown(monkeypatch):
    cercado = '```json\n{\n  "acao": "musica",\n  "musica_query": "Elis Regina",\n  "pergunta": null,\n  "responde_discussao": false\n}\n```'
    monkeypatch.setattr(atendimento, "gerar_classificacao", lambda *a, **k: cercado)
    dados = atendimento.interpretar("toca Elis", [], {})
    assert dados["acao"] == "musica" and dados["musica_query"] == "Elis Regina"


def test_interpretar_json_invalido_pede_esclarecimento(monkeypatch):
    monkeypatch.setattr(atendimento, "gerar_classificacao", lambda *a, **k: "não sei")
    dados = atendimento.interpretar("oi", [], {})
    assert dados["acao"] == "conversar" and dados["pergunta"]
