import httpx
import pytest

from app.tts import client as tts_client


class _FakeResponse:
    def __init__(self, status_code=200, content=b"audio-bytes", json_data=None, headers=None):
        self.status_code = status_code
        self.content = content
        self._json_data = json_data or {}
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("erro", request=None, response=self)

    def json(self):
        return self._json_data


class _FakeClient:
    def __init__(self, respostas):
        self._respostas = list(respostas)
        self.chamadas = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, **kwargs):
        self.chamadas.append(("post", url, kwargs))
        return self._respostas.pop(0)

    def delete(self, url, **kwargs):
        self.chamadas.append(("delete", url, kwargs))
        return self._respostas.pop(0)

    def get(self, url, **kwargs):
        self.chamadas.append(("get", url, kwargs))
        return self._respostas.pop(0)


class _FakeStreamResponse:
    def __init__(self, status_code=200, chunks=(b"mp3-data",), headers=None):
        self.status_code = status_code
        self._chunks = list(chunks)
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def iter_bytes(self):
        yield from self._chunks

    def read(self):
        return b"".join(self._chunks)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("erro", request=None, response=self)


class _FakeStreamClient:
    def __init__(self, respostas):
        self._respostas = list(respostas)
        self.chamadas = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def stream(self, method, url, **kwargs):
        self.chamadas.append((method, url, kwargs))
        return self._respostas.pop(0)


def _habilitar_elevenlabs(monkeypatch):
    monkeypatch.setattr(tts_client.settings, "elevenlabs_api_key", "fake-key")
    monkeypatch.setattr(tts_client.settings, "elevenlabs_voice_id", "voz-padrao")


def test_tts_habilitado_falso_sem_api_key(monkeypatch):
    monkeypatch.setattr(tts_client.settings, "elevenlabs_api_key", "")
    assert tts_client.tts_habilitado() is False


def test_tts_habilitado_com_voice_id_explicito(monkeypatch):
    monkeypatch.setattr(tts_client.settings, "elevenlabs_api_key", "fake-key")
    monkeypatch.setattr(tts_client.settings, "elevenlabs_voice_id", "")
    assert tts_client.tts_habilitado("voz-especifica") is True


def test_construir_voice_settings_aplica_preset_do_tipo_bloco(monkeypatch):
    monkeypatch.setattr(tts_client.random, "uniform", lambda a, b: 0.0)
    settings_musica = tts_client._construir_voice_settings("musica", None, False)
    settings_comentario = tts_client._construir_voice_settings("comentario", None, False)
    assert settings_musica["stability"] < settings_comentario["stability"]
    assert set(settings_musica) == {"stability", "similarity_boost"}


@pytest.mark.parametrize("tipo_bloco", ["escalada", "servico", "plantao", "reporter", "encerramento"])
def test_construir_voice_settings_categorias_de_noticia_tem_preset_proprio(monkeypatch, tipo_bloco):
    monkeypatch.setattr(tts_client.random, "uniform", lambda a, b: 0.0)
    resultado = tts_client._construir_voice_settings(tipo_bloco, None, False)
    padrao = tts_client._VOICE_SETTINGS_PADRAO
    assert resultado["stability"] != pytest.approx(padrao["stability"])


def test_construir_voice_settings_bloco_customizado_reconhece_prefixo(monkeypatch):
    monkeypatch.setattr(tts_client.random, "uniform", lambda a, b: 0.0)
    a = tts_client._construir_voice_settings("Musica Vaneira", None, False)
    b = tts_client._construir_voice_settings("musica", None, False)
    assert a == b


def test_construir_voice_settings_clampa_valores():
    resultado = tts_client._construir_voice_settings("noticia", "calmo", False)
    assert 0.0 <= resultado["stability"] <= 1.0
    assert set(resultado) == {"stability", "similarity_boost"}


def test_construir_voice_settings_clonada_forca_similarity_alto():
    resultado = tts_client._construir_voice_settings("comentario", None, True)
    assert resultado["similarity_boost"] == tts_client._SIMILARITY_BOOST_CLONE
    assert set(resultado) == {"stability", "similarity_boost"}


def test_sintetizar_audio_clonada_usa_eleven_v4(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeClient([_FakeResponse(status_code=200, content=b"mp3-data")])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    tts_client.sintetizar_audio("ola", eh_clonada=True)
    payload = fake.chamadas[0][2]["json"]
    assert payload["model_id"] == "eleven_v4"
    assert set(payload["voice_settings"]) == {"stability", "similarity_boost"}
    assert payload["voice_settings"]["similarity_boost"] == 0.8


def test_v4_le_roteiro_e_recebe_contexto():
    _, payload = tts_client._preparar_sintese(
        "Olá! [laughs] Que dia...... [surpreso] Bora.", "comentario", "calmo", True, "Fala anterior.")
    assert payload["model_id"] == "eleven_v4"
    # [laughs] sai (risada sintética no meio da fala); sem emoção do roteiro, entra a do tom.
    assert payload["text"] == "[calm] Olá! Que dia [pause] Bora."
    assert payload["previous_text"] == "Fala anterior."
    assert payload["language_code"] == "pt"
    assert set(payload["voice_settings"]) == {"stability", "similarity_boost"}
    assert payload["voice_settings"]["similarity_boost"] == 0.8


def test_v4_sem_tag_inline_mantem_tag_por_tom():
    _, payload = tts_client._preparar_sintese("Boa noite.", "comentario", "calmo", False, None)
    assert payload["text"] == "[calm] Boa noite."


def test_sintetizar_audio_converte_reticencias_duplas_em_pause(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeClient([_FakeResponse(status_code=200, content=b"mp3-data")])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    tts_client.sintetizar_audio("Bom dia ouvintes...... Vamos falar de futebol.")
    payload = fake.chamadas[0][2]["json"]
    assert "[pause]" in payload["text"]
    assert "......" not in payload["text"]


def test_sintetizar_audio_preserva_reticencia_simples(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeClient([_FakeResponse(status_code=200, content=b"mp3-data")])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    tts_client.sintetizar_audio("Bom dia ouvintes... vamos comecar.")
    payload = fake.chamadas[0][2]["json"]
    assert "[pause]" not in payload["text"]
    assert "..." in payload["text"]


def test_sintetizar_audio_preserva_tag_permitida(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeClient([_FakeResponse(status_code=200, content=b"mp3-data")])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    tts_client.sintetizar_audio("[excited] Vamos comecar o programa!")
    payload = fake.chamadas[0][2]["json"]
    assert "[excited]" in payload["text"]


def test_sintetizar_audio_remove_tag_fora_da_whitelist(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeClient([_FakeResponse(status_code=200, content=b"mp3-data")])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    tts_client.sintetizar_audio("[surpreso] Nao acredito nessa noticia.")
    payload = fake.chamadas[0][2]["json"]
    assert "[surpreso]" not in payload["text"]
    assert "Nao acredito nessa noticia." in payload["text"]


def test_sintetizar_audio_tag_inline_suprime_tag_por_tom(monkeypatch):
    """Fala que ja vem com tag de emocao do LLM nao deve levar tambem o prefixo estatico
    [calm] do tom classificado -- evita empilhar duas instrucoes de emocao conflitantes."""
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeClient([_FakeResponse(status_code=200, content=b"mp3-data")])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    tts_client.sintetizar_audio("[excited] Que noticia otima.", tom="calmo")
    payload = fake.chamadas[0][2]["json"]
    assert payload["text"].count("[") == 1


def test_sintetizar_audio_sem_tag_inline_mantem_tag_por_tom(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeClient([_FakeResponse(status_code=200, content=b"mp3-data")])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    tts_client.sintetizar_audio("Vamos com calma agora.", tom="calmo")
    payload = fake.chamadas[0][2]["json"]
    assert payload["text"].startswith("[calm]")


def test_sintetizar_audio_converte_valor_monetario_por_extenso(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeClient([_FakeResponse(status_code=200, content=b"mp3-data")])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    tts_client.sintetizar_audio("So hoje por R$ 19,90!")
    payload = fake.chamadas[0][2]["json"]
    assert payload["text"] == "So hoje por dezenove reais e noventa centavos!"


def test_sintetizar_audio_devolve_bytes(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeClient([_FakeResponse(status_code=200, content=b"mp3-data")])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    audio = tts_client.sintetizar_audio("ola ouvintes", tipo_bloco="abertura", tom="energico")
    assert audio == b"mp3-data"


def test_sintetizar_audio_faz_retry_em_429(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    monkeypatch.setattr(tts_client.time, "sleep", lambda segundos: None)
    fake = _FakeClient(
        [
            _FakeResponse(status_code=429, headers={"retry-after": "0"}),
            _FakeResponse(status_code=200, content=b"mp3-final"),
        ]
    )
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    audio = tts_client.sintetizar_audio("ola")
    assert audio == b"mp3-final"
    assert len(fake.chamadas) == 2


def test_sintetizar_audio_levanta_erro_em_falha_definitiva(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeClient([_FakeResponse(status_code=500)])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    with pytest.raises(httpx.HTTPStatusError):
        tts_client.sintetizar_audio("ola")


def test_sintetizar_audio_stream_devolve_bytes(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeStreamClient([_FakeStreamResponse(status_code=200, chunks=[b"parte1", b"parte2"])])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    audio = b"".join(tts_client.sintetizar_audio_stream("ola ouvintes", tipo_bloco="abertura", tom="energico"))
    assert audio == b"parte1parte2"


def test_sintetizar_audio_stream_usa_endpoint_de_streaming(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeStreamClient([_FakeStreamResponse(status_code=200, chunks=[b"x"])])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    list(tts_client.sintetizar_audio_stream("ola", "voz-x"))
    metodo, url, _kwargs = fake.chamadas[0]
    assert metodo == "POST"
    assert url == tts_client._ELEVENLABS_STREAM_URL.format(voice_id="voz-x")


def test_sintetizar_audio_stream_faz_retry_em_429(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    monkeypatch.setattr(tts_client.time, "sleep", lambda segundos: None)
    fake = _FakeStreamClient(
        [
            _FakeStreamResponse(status_code=429, headers={"retry-after": "0"}),
            _FakeStreamResponse(status_code=200, chunks=[b"mp3-final"]),
        ]
    )
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    audio = b"".join(tts_client.sintetizar_audio_stream("ola"))
    assert audio == b"mp3-final"
    assert len(fake.chamadas) == 2


def test_stream_interrompido_libera_vaga_sem_repetir_geracao(monkeypatch):
    import json
    from app.guardrails import provedores
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeStreamClient([_FakeStreamResponse(chunks=[b"inicio", b"fim"])])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)
    stream = tts_client.sintetizar_audio_stream("Não duplicar esta fala.")
    assert next(stream) == b"inicio"
    chave = provedores._chave("tts")
    assert len(json.loads(provedores.redis_client.get(chave))["ativos"]) == 1
    stream.close()
    assert json.loads(provedores.redis_client.get(chave))["ativos"] == {}
    assert len(fake.chamadas) == 1


def test_sintetizar_audio_stream_levanta_erro_em_falha_definitiva(monkeypatch):
    """Erro precisa subir ANTES do primeiro yield -- e' o que deixa o endpoint /tts ainda
    converter pra HTTPException normal em vez de truncar uma StreamingResponse ja iniciada
    (ver docstring de sintetizar_audio_stream e uso em app.live.router.gerar_audio_fala)."""
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeStreamClient([_FakeStreamResponse(status_code=500)])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    with pytest.raises(httpx.HTTPStatusError):
        next(tts_client.sintetizar_audio_stream("ola"))


def test_clonar_voz_devolve_voice_id(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeClient([_FakeResponse(status_code=200, json_data={"voice_id": "novo-id"})])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    voice_id = tts_client.clonar_voz("Minha voz", b"audio", "audio/mpeg", "amostra.mp3")
    assert voice_id == {"voice_id": "novo-id", "requires_verification": False}


def test_clone_multiplos_arquivos_preserva_verificacao(monkeypatch):
    fake = _FakeClient([_FakeResponse(json_data={"voice_id": "id", "requires_verification": True})])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)
    amostras = [("a.wav", b"one", "audio/wav"), ("b.m4a", b"two", "audio/mp4")]
    assert tts_client.clonar_voz("Voz", amostras=amostras)["requires_verification"] is True
    assert fake.chamadas[0][2]["files"] == [("files", a) for a in amostras]


@pytest.mark.parametrize("texto,esperado", [
    # Troca de emoção no meio da fala: a voz salta de tom (docs/benchmarks/2026-11-23-entrega-voz).
    ("[calm] Rádio Vila Ventura, Marta aqui, [excited] companhia para o seu dia!",
     "[calm] Rádio Vila Ventura, Marta aqui, companhia para o seu dia!"),
    # A primeira emoção pedida vale pra fala inteira, mesmo com texto antes dela (ex.: frase de
    # contingência que app.live.promessas.garantir_contingencia põe no começo).
    ("Boa tarde! [excited] Vem comigo.", "[excited] Boa tarde! Vem comigo."),
    ("Frase de contingência. [excited] Bom dia!", "[excited] Frase de contingência. Bom dia!"),
    ("[pause] [excited] Bom dia", "[excited] [pause] Bom dia"),
    ("aqui[calm] companhia pro seu dia", "[calm] aqui companhia pro seu dia"),
    # Risada e suspiro sintéticos saem como som de efeito no meio da fala.
    ("[laughs] Eu achava mania. [sighs] Era estratégia pura.", "Eu achava mania. Era estratégia pura."),
    ("[excited] Olha só! [whispers] segredo [sarcastic] claro.", "[excited] Olha só! segredo claro."),
])
def test_direcao_vocal_so_abre_a_fala(texto, esperado):
    _, payload = tts_client._preparar_sintese(texto, "comentario", "neutro", False, None)
    assert payload["text"] == esperado


def test_direcao_do_roteiro_prevalece_sobre_a_do_tom():
    _, payload = tts_client._preparar_sintese("Frase de contingência. [excited] Bom dia!", "comentario", "calmo",
                                              False, None)
    assert payload["text"] == "[excited] Frase de contingência. Bom dia!"


@pytest.mark.parametrize("texto,esperado", [
    # Reticência dupla emendando a mesma frase não vira [pause].
    ("aqui na Rádio Ipê Dourado...... a viola que acompanha o seu dia.",
     "aqui na Rádio Ipê Dourado, a viola que acompanha o seu dia."),
    ("ela acompanha...... e acompanhar é coisa de quem gosta.", "ela acompanha, e acompanhar é coisa de quem gosta."),
    ("Então escolhe uma dessas duas gavetas hoje,......", "Então escolhe uma dessas duas gavetas hoje."),
    ("Bom dia......\n\nvamos falar.", "Bom dia, vamos falar."),
    # A palavra depois da tag decide, não o colchete.
    ("Bom dia...... [excited] vamos.", "[excited] Bom dia, vamos."),
    ("Bom dia......[Laughs] e saiu.", "Bom dia, e saiu."),
    # Antes de pontuação de fechamento a reticência só sai.
    ("Que dia......!", "Que dia!"),
    ("(e que dia......)", "(e que dia)"),
    # Entre frases continua sendo a pausa longa de verdade.
    ("O sorteado de hoje é...... Maria do Carmo!", "O sorteado de hoje é [pause] Maria do Carmo!"),
    ("Bom dia......\n\nVamos falar de futebol.", "Bom dia [pause]\n\nVamos falar de futebol."),
    ("Bom dia...... [excited] Vamos.", "[excited] Bom dia [pause] Vamos."),
    # Decide no texto do roteiro, antes da normalização (como app.live.orcamento.contar_pausas):
    # número e pronúncia em minúscula não apagam a pausa.
    ("O placar foi...... 3 a 1.", "O placar foi [pause] três a um."),
    ("E o sorteado de hoje é...... Wesley!", "E o sorteado de hoje é [pause] uésli!"),
])
def test_v4_pausa_longa_so_entre_frases(texto, esperado):
    _, payload = tts_client._preparar_sintese(texto, "comentario", "neutro", False, None,
                                              pronuncias={"Wesley": "uésli"})
    assert payload["text"] == esperado


@pytest.mark.parametrize("texto", [
    "aqui na Rádio Ipê Dourado...... a viola.", "Bom dia...... [excited] vamos.", "Que dia......!",
    "O placar foi...... 3 a 1.", "E o sorteado de hoje é...... Wesley!", "Bom dia...... [excited] Vamos.",
    "Então escolhe uma hoje,......", "Bom dia......\n\nVamos.",
])
def test_estimativa_conta_as_mesmas_pausas_que_o_tts_envia(texto):
    from app.live.orcamento import contar_pausas
    _, payload = tts_client._preparar_sintese(texto, "comentario", "neutro", False, None,
                                              pronuncias={"Wesley": "uésli"})
    assert contar_pausas(texto) == payload["text"].count("[pause]")


@pytest.mark.parametrize("texto,esperado", [
    ("[muito feliz] Olá [áudio]", " Olá "),
    ("[ CALM ] Olá", "[calm] Olá"),
    ("[tag [outra]] Olá", " Olá"),
])
def test_tags_espacos_acentos_e_aninhamento(texto, esperado):
    assert tts_client._sanitizar_tags_v3(texto) == esperado


@pytest.mark.parametrize("streaming", [False, True])
def test_perfil_e_formato_por_voz_no_payload(monkeypatch, streaming):
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeStreamClient([_FakeStreamResponse()]) if streaming else _FakeClient([_FakeResponse()])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)
    kwargs = dict(perfil="natural", pronuncias={"Locufy": "Locufai"}, formato="mp3_44100_192", texto_anterior="Antes.")
    if streaming:
        list(tts_client.sintetizar_audio_stream("[calm] Locufy às 14:30", **kwargs))
    else:
        tts_client.sintetizar_audio("[calm] Locufy às 14:30", **kwargs)
    payload = fake.chamadas[0][2]["json"]
    assert payload["model_id"] == "eleven_v4"
    assert payload["voice_settings"] == {"stability": 0.5, "similarity_boost": 0.75}
    assert "Locufai às catorze horas e trinta" in payload["text"]
    assert "output_format=mp3_44100_192" in fake.chamadas[0][1]
    assert payload["previous_text"] == "Antes."


def test_perfil_natural_v4_nao_tem_jitter_nem_calm_automatico():
    _, a = tts_client._preparar_sintese("Olá", "comentario", "calmo", True, None, perfil="natural")
    _, b = tts_client._preparar_sintese("Olá", "comentario", "calmo", True, None, perfil="natural")
    assert a == b
    assert a["text"] == "Olá"
    assert a["voice_settings"] == {"stability": 0.5, "similarity_boost": 0.8}


def test_obter_preview_url_sem_api_key(monkeypatch):
    monkeypatch.setattr(tts_client.settings, "elevenlabs_api_key", "")
    assert tts_client.obter_preview_url("voz-1") is None


def test_obter_preview_url_devolve_url(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeClient([_FakeResponse(status_code=200, json_data={"preview_url": "https://example.com/preview.mp3"})])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    assert tts_client.obter_preview_url("voz-1") == "https://example.com/preview.mp3"


def test_obter_preview_url_devolve_none_em_falha(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeClient([_FakeResponse(status_code=500)])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    assert tts_client.obter_preview_url("voz-1") is None


def test_obter_preview_url_cai_pra_shared_voices_quando_voz_da_library(monkeypatch):
    # voz premade (catalogo fixo em app/tts/voices.py) nao esta na conta -- GET /v1/voices/{id}
    # devolve voice_not_found (400); shared-voices e' onde a voz publica de fato existe.
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeClient(
        [
            _FakeResponse(status_code=400),
            _FakeResponse(
                status_code=200,
                json_data={"voices": [{"voice_id": "voz-1", "preview_url": "https://example.com/shared.mp3"}]},
            ),
        ]
    )
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    assert tts_client.obter_preview_url("voz-1") == "https://example.com/shared.mp3"
    assert fake.chamadas[1][1] == tts_client._ELEVENLABS_SHARED_VOICES_URL
    assert fake.chamadas[1][2]["params"] == {"search": "voz-1", "page_size": 1}


def test_obter_preview_url_shared_voices_sem_match_devolve_none(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeClient(
        [
            _FakeResponse(status_code=400),
            _FakeResponse(status_code=200, json_data={"voices": []}),
        ]
    )
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    assert tts_client.obter_preview_url("voz-1") is None


def test_excluir_voz_clonada_chama_delete(monkeypatch):
    _habilitar_elevenlabs(monkeypatch)
    fake = _FakeClient([_FakeResponse(status_code=200)])
    monkeypatch.setattr(tts_client.httpx, "Client", lambda **kwargs: fake)

    tts_client.excluir_voz_clonada("voz-1")
    assert fake.chamadas[0][0] == "delete"


def test_idioma_portugues_sempre_enviado():
    _, payload = tts_client._preparar_sintese('Olá!', None, None, False, None)
    assert payload.get('language_code') == 'pt'


@pytest.mark.parametrize('stream', [False, True])
def test_consumo_voz_conta_caracteres_enviados_e_aguarda_entrega(monkeypatch, stream):
    from unittest.mock import Mock
    _habilitar_elevenlabs(monkeypatch)
    headers = {'character-cost': '3', 'request-id': 'req-consumo'}
    fake = (_FakeStreamClient([_FakeStreamResponse(headers=headers)]) if stream
            else _FakeClient([_FakeResponse(headers=headers)]))
    monkeypatch.setattr(tts_client.httpx, 'Client', lambda **kw: fake)
    concluir = Mock()
    monkeypatch.setattr(tts_client, 'reservar', lambda *a, **kw: 'uso-voz')
    monkeypatch.setattr(tts_client, 'concluir', concluir)
    gerar = tts_client.sintetizar_audio_stream if stream else tts_client.sintetizar_audio
    resultado = gerar('Texto bem maior que três caracteres.', reutilizar_audio=False)
    if stream:
        b''.join(resultado)
    # O cabeçalho (3) é crédito do provedor: a quantidade cobrada é o texto enviado.
    custo = len('Texto bem maior que três caracteres.') / 1000 * tts_client.settings.ia_custo_tts[
        tts_client.settings.elevenlabs_model]
    concluir.assert_called_once_with('uso-voz', custo, unidades={'caracteres': len('Texto bem maior que três caracteres.')},
                                    entregue=None, request_id='req-consumo')


@pytest.mark.parametrize('stream', [False, True])
def test_audio_vazio_nao_gera_cobranca(monkeypatch, stream):
    from unittest.mock import Mock
    _habilitar_elevenlabs(monkeypatch)
    fake = (_FakeStreamClient([_FakeStreamResponse(chunks=())]) if stream
            else _FakeClient([_FakeResponse(content=b'')]))
    monkeypatch.setattr(tts_client.httpx, 'Client', lambda **kw: fake)
    concluir, falhar = Mock(), Mock()
    monkeypatch.setattr(tts_client, 'reservar', lambda *a, **kw: 'uso-vazio')
    monkeypatch.setattr(tts_client, 'concluir', concluir)
    monkeypatch.setattr(tts_client, 'falhar', falhar)
    with pytest.raises(tts_client.HTTPException):
        if stream:
            b''.join(tts_client.sintetizar_audio_stream('Oi', reutilizar_audio=False))
        else:
            tts_client.sintetizar_audio('Oi', reutilizar_audio=False)
    concluir.assert_not_called()
    falhar.assert_called_once_with('uso-vazio')


@pytest.mark.parametrize('cabecalho', [{}, {'character-cost': '0'}, {'character-cost': '1'},
                                       {'character-cost': 'inválido'}])
def test_cabecalho_do_provedor_nao_altera_a_quantidade_cobrada(cabecalho):
    assert tts_client.unidades_sintese(_FakeResponse(headers=cabecalho), {'text': 'Oi'}) == {'caracteres': 2}
