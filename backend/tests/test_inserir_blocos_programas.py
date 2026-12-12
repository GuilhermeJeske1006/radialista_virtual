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


def test_por_blocos_nao_empilha_8_vinhetas_e_cria_rotacao_max_1_por_bloco(client, account, auth_headers):
    headers, p1, _ = _criar_radialista_e_programas(client, account, auth_headers)
    cat_vinhetas = client.post("/categorias-vinheta", json={"nome": "Vinhetas"}, headers=headers).json()
    arquivos = [
        ("arquivos", (f"passagem-{i}.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))
        for i in range(8)
    ]
    criadas = client.post(
        "/biblioteca-audio",
        data={"categoria_id": str(cat_vinhetas["id"])},
        files=arquivos,
        headers=headers,
    ).json()
    assert len(criadas) == 8
    assert all(v["papel"] == "passagem" for v in criadas)

    blocos = [f"vinheta:{v['id']}" for v in criadas]

    # 1. dry_run devolve prévia sem alterar o programa no banco.
    antes = client.get(f"/config/programas/{p1['id']}", headers=headers).json()["estrutura_blocos"]
    previa = client.post(
        "/config/programas/inserir-blocos",
        json={"programa_ids": [p1["id"]], "blocos": blocos, "modo": "por_blocos", "dry_run": True},
        headers=headers,
    )
    assert previa.status_code == 200
    assert client.get(f"/config/programas/{p1['id']}", headers=headers).json()["estrutura_blocos"] == antes
    assert client.get(f"/config/programas/{p1['id']}/vinhetas-pool", headers=headers).json() == [] or all(
        not x["no_pool_manual"]
        for x in client.get(f"/config/programas/{p1['id']}/vinhetas-pool", headers=headers).json()
    )

    # 2. Aplicação real: no máximo 1 vinheta por bloco, sem vinhetas seguidas, todas 8 na rotação.
    resp = client.post(
        "/config/programas/inserir-blocos",
        json={"programa_ids": [p1["id"]], "blocos": blocos, "modo": "por_blocos"},
        headers=headers,
    )
    assert resp.status_code == 200
    res = resp.json()[0]
    estrutura = res["estrutura_blocos"]
    assert res["pool_totais"]["passagem"] >= 8
    # Nenhum bloco editorial pode ter mais de 1 vinheta.
    for seg in res["blocos_resumo"]:
        if seg["tipo"] == "bloco":
            assert seg["vinhetas_count"] <= 1, res["blocos_resumo"]
    # Nenhuma vinheta pode ficar colada a outra vinheta (incluindo wrap cíclico).
    for i, item in enumerate(estrutura):
        prox = estrutura[(i + 1) % len(estrutura)]
        assert not (item.startswith("vinheta:") and prox.startswith("vinheta:")), estrutura
    # Deve usar slot rotativo em vez de despejar os 8 IDs de uma vez.
    assert "vinheta:passagem" in estrutura
    assert sum(1 for b in estrutura if b == "vinheta:passagem") <= 3

    # Pool exposto na API e remoção de 1 item do pool não apaga da biblioteca.
    pool = client.get(f"/config/programas/{p1['id']}/vinhetas-pool", headers=headers).json()
    manuais_passagem = [x for x in pool if x["no_pool_manual"] and x["papel"] == "passagem"]
    assert len(manuais_passagem) == 8

    del_resp = client.delete(
        f"/config/programas/{p1['id']}/vinhetas-pool/{criadas[0]['id']}",
        headers=headers,
    )
    assert del_resp.status_code == 204
    assert any(v["id"] == criadas[0]["id"] for v in client.get("/biblioteca-audio", headers=headers).json())


def test_por_blocos_separa_papeis_agrupa_break_emoldura_e_bloqueia_efeito(client, account, auth_headers):
    headers, p1, _ = _criar_radialista_e_programas(client, account, auth_headers)
    cat_ab = client.post("/categorias-vinheta", json={"nome": "Abertura"}, headers=headers).json()
    cat_vin = client.post("/categorias-vinheta", json={"nome": "Vinhetas"}, headers=headers).json()
    cat_enc = client.post("/categorias-vinheta", json={"nome": "Encerramento"}, headers=headers).json()
    cat_ef = client.post("/categorias-vinheta", json={"nome": "Efeitos Sonoros"}, headers=headers).json()

    v_ab = client.post(
        "/biblioteca-audio",
        data={"categoria_id": str(cat_ab["id"])},
        files=[("arquivos", ("ab1.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))],
        headers=headers,
    ).json()[0]
    v_pass = client.post(
        "/biblioteca-audio",
        data={"categoria_id": str(cat_vin["id"])},
        files=[("arquivos", ("pass1.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))],
        headers=headers,
    ).json()[0]
    v_ida = client.post(
        "/biblioteca-audio",
        data={"categoria_id": str(cat_vin["id"]), "papel": "ida_intervalo"},
        files=[("arquivos", ("ida.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))],
        headers=headers,
    ).json()[0]
    v_volta = client.post(
        "/biblioteca-audio",
        data={"categoria_id": str(cat_vin["id"]), "papel": "volta_intervalo"},
        files=[("arquivos", ("volta.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))],
        headers=headers,
    ).json()[0]
    v_enc = client.post(
        "/biblioteca-audio",
        data={"categoria_id": str(cat_enc["id"])},
        files=[("arquivos", ("enc.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))],
        headers=headers,
    ).json()[0]
    v_ef = client.post(
        "/biblioteca-audio",
        data={"categoria_id": str(cat_ef["id"])},
        files=[("arquivos", ("aplausos.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))],
        headers=headers,
    ).json()[0]
    spots = client.post(
        "/patrocinadores/lote",
        files=[
            ("arquivos", ("spot1.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg")),
            ("arquivos", ("spot2.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg")),
        ],
        headers=headers,
    ).json()

    blocos = [
        f"vinheta:{v_ab['id']}",
        f"vinheta:{v_pass['id']}",
        f"vinheta:{v_ida['id']}",
        f"vinheta:{v_volta['id']}",
        f"vinheta:{v_enc['id']}",
        f"vinheta:{v_ef['id']}",
        f"patrocinador:{spots[0]['id']}",
        f"patrocinador:{spots[1]['id']}",
    ]
    resp = client.post(
        "/config/programas/inserir-blocos",
        json={"programa_ids": [p1["id"]], "blocos": blocos, "modo": "por_blocos"},
        headers=headers,
    )
    assert resp.status_code == 200
    res = resp.json()[0]
    estrutura = res["estrutura_blocos"]

    # Abertura no índice 0 (promovida a slot de rotação junto com a automática do programa).
    assert estrutura[0] == "vinheta:abertura"
    # Encerramento e efeito nunca entram em estrutura_blocos.
    assert f"vinheta:{v_enc['id']}" not in estrutura
    assert f"vinheta:{v_ef['id']}" not in estrutura
    assert f"vinheta:{v_ef['id']}" in res["ignorados"]
    assert any("cartwall" in a.lower() for a in res["avisos"])

    # Break comercial agrupado e emoldurado por ida_intervalo e volta_intervalo.
    idx_ida = estrutura.index("vinheta:ida_intervalo")
    assert estrutura[idx_ida + 1] == f"patrocinador:{spots[0]['id']}"
    assert estrutura[idx_ida + 2] == f"patrocinador:{spots[1]['id']}"
    assert estrutura[idx_ida + 3] == "vinheta:volta_intervalo"


def test_por_blocos_em_programa_com_relogio_alimenta_pecas_e_emoldura_intervalo(
    client, account, auth_headers, db_session
):
    import datetime
    from app.live import relogio as r
    from app.live.router import _pecas_do_relogio
    from app.models.programa import Programa

    headers, p1, _ = _criar_radialista_e_programas(client, account, auth_headers)
    # Ativa Relógio A no programa.
    resp_rel = client.put(
        f"/config/programas/{p1['id']}/relogio",
        json=r.PRESETS["A"].model_dump(),
        headers=headers,
    )
    assert resp_rel.status_code == 200

    cat_ab = client.post("/categorias-vinheta", json={"nome": "Abertura"}, headers=headers).json()
    cat_vin = client.post("/categorias-vinheta", json={"nome": "Vinhetas"}, headers=headers).json()
    v_ab = client.post(
        "/biblioteca-audio",
        data={"categoria_id": str(cat_ab["id"])},
        files=[("arquivos", ("ab_manual.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))],
        headers=headers,
    ).json()[0]
    v_ida = client.post(
        "/biblioteca-audio",
        data={"categoria_id": str(cat_vin["id"]), "papel": "ida_intervalo"},
        files=[("arquivos", ("ida.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))],
        headers=headers,
    ).json()[0]
    v_volta = client.post(
        "/biblioteca-audio",
        data={"categoria_id": str(cat_vin["id"]), "papel": "volta_intervalo"},
        files=[("arquivos", ("volta.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))],
        headers=headers,
    ).json()[0]
    spot = client.post(
        "/patrocinadores/lote",
        files=[("arquivos", ("spot.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))],
        headers=headers,
    ).json()[0]

    resp = client.post(
        "/config/programas/inserir-blocos",
        json={
            "programa_ids": [p1["id"]],
            "blocos": [
                f"vinheta:{v_ab['id']}",
                f"vinheta:{v_ida['id']}",
                f"vinheta:{v_volta['id']}",
                f"patrocinador:{spot['id']}",
            ],
            "modo": "por_blocos",
        },
        headers=headers,
    )
    assert resp.status_code == 200
    res = resp.json()[0]
    assert res["usa_relogio"] is True
    # Vinhetas não poluem estrutura_blocos do relógio; patrocinador entra.
    assert f"vinheta:{v_ab['id']}" not in res["estrutura_blocos"]
    assert f"patrocinador:{spot['id']}" in res["estrutura_blocos"]

    programa = db_session.get(Programa, p1["id"])
    pecas = _pecas_do_relogio(db_session, account, programa)
    # Antes: automática + manual na rotação. Agora o vínculo explícito tem prioridade.
    assert [v.id for v in pecas.vinhetas_abertura] == [v_ab["id"]]
    assert pecas.vinhetas_abertura[0].nome == "ab_manual"
    alternado = _pecas_do_relogio(db_session, account, programa,
                                relogio=r.PRESETS["A"].model_copy(update={"preferir_abertura_vinculada": False}))
    assert len(alternado.vinhetas_abertura) >= 2
    assert any(p.id == v_ab["id"] for p in pecas.vinhetas_abertura)
    assert [p.id for p in pecas.vinhetas_ida_intervalo] == [v_ida["id"]]
    assert [p.id for p in pecas.vinhetas_volta_intervalo] == [v_volta["id"]]

    # Relógio toca EXATAMENTE 1 abertura por edição (nunca empilha as 2), e emoldura o intervalo.
    oc = r.Ocorrencia(
        inicio=datetime.datetime(2026, 8, 10, 11, 0, tzinfo=datetime.timezone.utc),
        fim=datetime.datetime(2026, 8, 10, 12, 0, tzinfo=datetime.timezone.utc),
        data=datetime.date(2026, 8, 10),
    )
    espelho = r.montar_espelho(r.PRESETS["A"], oc, pecas=pecas)
    decisao = r._Decisao(espelho, oc, oc.inicio, r.formato_pelo_booleano(False), None, set(), pecas, r.CONFIG_PADRAO)
    pecas_abertura = decisao._pecas_da_etapa(espelho[0])
    assert sum(1 for _, tipo, _ in pecas_abertura if tipo == "vinheta") == 1
    from app.live.previa_relogio import previa
    preview = previa(programa, r.PRESETS["A"], oc.data, "UTC", pecas)
    abertura_preview = [p for p in preview["etapas"][0]["pecas"] if p["tipo"] == "vinheta"]
    abertura_player = [p for _, tipo, p in pecas_abertura if tipo == "vinheta"]
    assert [p["id"] for p in abertura_preview] == [p.id for p in abertura_player]
    assert abertura_preview[0]["nome"] == "ab_manual"

    etapa_intervalo = next(e for e in espelho if e.tipo_efetivo == "intervalo")
    itens_break = decisao._itens_do_intervalo(etapa_intervalo)
    assert [tipo for _, tipo, _ in itens_break] == ["vinheta", "patrocinador", "vinheta"]
    assert itens_break[0][2].id == v_ida["id"]
    assert itens_break[-1][2].id == v_volta["id"]


def test_rotacao_ao_vivo_alterna_vinhetas_sem_repetir_e_respeita_promocao(
    client, account, auth_headers, db_session
):
    from app.vinhetas.rotacao import selecionar_vinheta_rotacao

    headers, p1, _ = _criar_radialista_e_programas(client, account, auth_headers)
    cat_vin = client.post("/categorias-vinheta", json={"nome": "Vinhetas"}, headers=headers).json()
    v1 = client.post(
        "/biblioteca-audio",
        data={"categoria_id": str(cat_vin["id"]), "uso": "generica"},
        files=[("arquivos", ("gen1.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))],
        headers=headers,
    ).json()[0]
    v2 = client.post(
        "/biblioteca-audio",
        data={"categoria_id": str(cat_vin["id"]), "uso": "promocao"},
        files=[("arquivos", ("promo2.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))],
        headers=headers,
    ).json()[0]

    resp = client.post(
        "/config/programas/inserir-blocos",
        json={"programa_ids": [p1["id"]], "blocos": [f"vinheta:{v1['id']}", f"vinheta:{v2['id']}"], "modo": "por_blocos"},
        headers=headers,
    )
    assert resp.status_code == 200

    escolhidas = [
        selecionar_vinheta_rotacao(db_session, account.id, p1["id"], "passagem").id
        for _ in range(4)
    ]
    # Alterna entre as vinhetas do pool sem repetir a mesma duas vezes seguidas.
    assert len(set(escolhidas)) >= 2
    for a, b in zip(escolhidas, escolhidas[1:]):
        assert a != b

    # Com filtro bloqueando promoção (F10 após notícia), nunca devolve v2.
    sem_promo = [
        selecionar_vinheta_rotacao(
            db_session, account.id, p1["id"], "passagem", filtro=lambda v: v.uso != "promocao"
        ).id
        for _ in range(3)
    ]
    assert v2["id"] not in sem_promo


def test_reorganizar_blocos_limpa_legado_empilhado_e_preenche_papel(client, account, auth_headers, db_session):
    from app.models.biblioteca_audio import BibliotecaAudioItem
    from app.models.programa import Programa

    headers, p1, _ = _criar_radialista_e_programas(client, account, auth_headers)
    cat_vin = client.post("/categorias-vinheta", json={"nome": "Vinhetas"}, headers=headers).json()
    cat_ef = client.post("/categorias-vinheta", json={"nome": "Efeitos Sonoros"}, headers=headers).json()
    cat_enc = client.post("/categorias-vinheta", json={"nome": "Encerramento"}, headers=headers).json()

    criadas = client.post(
        "/biblioteca-audio",
        data={"categoria_id": str(cat_vin["id"])},
        files=[
            ("arquivos", (f"legado-{i}.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))
            for i in range(5)
        ],
        headers=headers,
    ).json()
    efeito = client.post(
        "/biblioteca-audio",
        data={"categoria_id": str(cat_ef["id"])},
        files=[("arquivos", ("buzina.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))],
        headers=headers,
    ).json()[0]
    enc = client.post(
        "/biblioteca-audio",
        data={"categoria_id": str(cat_enc["id"])},
        files=[("arquivos", ("fim.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg"))],
        headers=headers,
    ).json()[0]
    spots = client.post(
        "/patrocinadores/lote",
        files=[
            ("arquivos", ("s1.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg")),
            ("arquivos", ("s2.mp3", io.BytesIO(_mp3_sintetico()), "audio/mpeg")),
        ],
        headers=headers,
    ).json()

    # Simula estado antigo de produção: papel=None e todas vinhetas empilhadas na estrutura_blocos.
    for vid in [*(v["id"] for v in criadas), efeito["id"], enc["id"]]:
        item_db = db_session.get(BibliotecaAudioItem, vid)
        item_db.papel = None
    prog = db_session.get(Programa, p1["id"])
    prog.estrutura_blocos = [
        "abertura",
        *[f"vinheta:{v['id']}" for v in criadas],
        f"vinheta:{efeito['id']}",
        f"vinheta:{enc['id']}",
        "musica",
        f"patrocinador:{spots[0]['id']}",
        "comentario",
        "musica",
        f"patrocinador:{spots[1]['id']}",
        "noticia",
        "musica",
    ]
    db_session.commit()

    resp = client.post(f"/config/programas/{p1['id']}/reorganizar-blocos", headers=headers)
    assert resp.status_code == 200
    res = resp.json()
    estrutura = res["estrutura_blocos"]

    # Sem vinhetas consecutivas e no máximo 1 vinheta por bloco editorial.
    for i, item in enumerate(estrutura):
        prox = estrutura[(i + 1) % len(estrutura)]
        assert not (item.startswith("vinheta:") and prox.startswith("vinheta:")), estrutura
    for seg in res["blocos_resumo"]:
        if seg["tipo"] == "bloco":
            assert seg["vinhetas_count"] <= 1, res["blocos_resumo"]

    # Efeito e encerramento removidos da estrutura; comerciais agrupados no break.
    assert f"vinheta:{efeito['id']}" not in estrutura
    assert f"vinheta:{enc['id']}" not in estrutura
    idx_s1 = estrutura.index(f"patrocinador:{spots[0]['id']}")
    assert estrutura[idx_s1 + 1] == f"patrocinador:{spots[1]['id']}"

    # Papéis inferidos gravados no banco para os itens legados.
    db_session.expire_all()
    assert db_session.get(BibliotecaAudioItem, criadas[0]["id"]).papel == "passagem"
    assert db_session.get(BibliotecaAudioItem, efeito["id"]).papel == "efeito"
    assert db_session.get(BibliotecaAudioItem, enc["id"]).papel == "encerramento"
    assert res["pool_totais"]["passagem"] >= 5
    assert res["pool_totais"]["encerramento"] >= 1
