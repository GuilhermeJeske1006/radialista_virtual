import io

import pytest
from pydub.generators import Sine

from app.config.settings import settings


@pytest.fixture(autouse=True)
def _upload_dir_temporario(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))


def _mp3_sintetico() -> bytes:
    buffer = io.BytesIO()
    Sine(440).to_audio_segment(duration=500).export(buffer, format="mp3")
    return buffer.getvalue()


def _criar_radialista_e_programas(client, account, auth_headers):
    headers = auth_headers(account.id)
    radialista = client.post(
        "/config/radialistas",
        json={"nome_locutor": "Locutor Teste"},
        headers=headers,
    ).json()
    p1_resp = client.post(
        f"/config/radialistas/{radialista['id']}/programas",
        json={
            "nome": "Manha Show",
            "tom": "Alegre e descontraido",
            "horario_inicio": "08:00:00",
            "horario_fim": "12:00:00",
            "dias_semana": [1, 2, 3, 4, 5],
            "estrutura_blocos": ["abertura", "musica", "comentario", "musica", "noticia", "musica"],
        },
        headers=headers,
    )
    assert p1_resp.status_code == 201, p1_resp.text
    p1 = p1_resp.json()
    p2_resp = client.post(
        f"/config/radialistas/{radialista['id']}/programas",
        json={
            "nome": "Tarde Livre",
            "tom": "Leve e musical",
            "horario_inicio": "14:00:00",
            "horario_fim": "18:00:00",
            "dias_semana": [1, 2, 3, 4, 5],
            "estrutura_blocos": [],
        },
        headers=headers,
    )
    assert p2_resp.status_code == 201, p2_resp.text
    p2 = p2_resp.json()
    return headers, p1, p2


def test_inserir_blocos_intercalados_em_varios_programas(client, account, auth_headers):
    headers, p1, p2 = _criar_radialista_e_programas(client, account, auth_headers)

    vinhetas = client.post(
        "/biblioteca-audio",
        files=[
            ("arquivos", ("v1.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg")),
            ("arquivos", ("v2.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg")),
        ],
        headers=headers,
    ).json()
    comerciais = client.post(
        "/patrocinadores/lote",
        files=[("arquivos", ("spot1.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))],
        headers=headers,
    ).json()

    blocos = [f"vinheta:{vinhetas[0]['id']}", f"vinheta:{vinhetas[1]['id']}", f"patrocinador:{comerciais[0]['id']}"]
    resposta = client.post(
        "/config/programas/inserir-blocos",
        json={"programa_ids": [p1["id"], p2["id"]], "blocos": blocos, "modo": "intercalar"},
        headers=headers,
    )
    assert resposta.status_code == 200
    resultados = resposta.json()
    assert len(resultados) == 2

    # Programa 1 preserva o primeiro bloco (abertura / vinheta de abertura) e nao empilha insercoes lado a lado.
    est1 = resultados[0]["estrutura_blocos"]
    assert est1[0] == p1["estrutura_blocos"][0]
    assert resultados[0]["adicionados"] == blocos
    assert resultados[0]["ignorados"] == []
    for a, b in zip(est1, est1[1:]):
        assert not (a.startswith(("vinheta:", "patrocinador:")) and b.startswith(("vinheta:", "patrocinador:")))

    # Programa 2 tinha estrutura vazia: materializou roteiro padrao antes de inserir.
    est2 = resultados[1]["estrutura_blocos"]
    assert len(est2) > len(blocos)
    for b in blocos:
        assert b in est2


def test_inserir_blocos_evita_duplicados_e_suporta_fim_e_inicio(client, account, auth_headers):
    headers, p1, _ = _criar_radialista_e_programas(client, account, auth_headers)
    vinheta = client.post(
        "/biblioteca-audio",
        files=[("arquivos", ("v1.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))],
        headers=headers,
    ).json()[0]
    bloco = f"vinheta:{vinheta['id']}"

    r1 = client.post(
        "/config/programas/inserir-blocos",
        json={"programa_ids": [p1["id"]], "blocos": [bloco], "modo": "fim"},
        headers=headers,
    )
    assert r1.status_code == 200
    assert r1.json()[0]["estrutura_blocos"][-1] == bloco

    # Repetir com evitar_duplicados=True ignora sem duplicar.
    r2 = client.post(
        "/config/programas/inserir-blocos",
        json={"programa_ids": [p1["id"]], "blocos": [bloco], "modo": "inicio", "evitar_duplicados": True},
        headers=headers,
    )
    assert r2.status_code == 200
    assert r2.json()[0]["adicionados"] == []
    assert r2.json()[0]["ignorados"] == [bloco]

    # Com evitar_duplicados=False insere no inicio.
    r3 = client.post(
        "/config/programas/inserir-blocos",
        json={"programa_ids": [p1["id"]], "blocos": [bloco], "modo": "inicio", "evitar_duplicados": False},
        headers=headers,
    )
    assert r3.status_code == 200
    assert r3.json()[0]["estrutura_blocos"][0] == bloco


def test_inserir_blocos_valida_formato_e_dono_dos_recursos(client, account, account_factory, auth_headers):
    headers, p1, _ = _criar_radialista_e_programas(client, account, auth_headers)
    outra = account_factory(email="outra-insercao@a.com")
    vinheta_alheia = client.post(
        "/biblioteca-audio",
        files=[("arquivos", ("alheia.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))],
        headers=auth_headers(outra.id),
    ).json()[0]

    invalido = client.post(
        "/config/programas/inserir-blocos",
        json={"programa_ids": [p1["id"]], "blocos": ["musica"]},
        headers=headers,
    )
    assert invalido.status_code == 400

    alheio = client.post(
        "/config/programas/inserir-blocos",
        json={"programa_ids": [p1["id"]], "blocos": [f"vinheta:{vinheta_alheia['id']}"]},
        headers=headers,
    )
    assert alheio.status_code == 404

    programa_inexistente = client.post(
        "/config/programas/inserir-blocos",
        json={"programa_ids": [999999], "blocos": ["vinheta:999999"]},
        headers=headers,
    )
    assert programa_inexistente.status_code == 404
