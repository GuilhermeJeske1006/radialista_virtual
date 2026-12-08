from typing import Literal

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    anthropic_api_key: str
    wuzapi_base_url: str = "http://localhost:8080"
    wuzapi_user_token: str
    wuzapi_admin_token: str = ""
    wuzapi_webhook_url: str = "http://host.docker.internal:8000/webhook/whatsapp"
    locutor_nome: str = "Ze do Radio"
    # Ativo no deploy com worker separado; desligado conserva atendimento síncrono.
    whatsapp_worker_ativo: bool = False
    whatsapp_debounce_s: float = 6.0
    whatsapp_agrupamento_max_s: float = 60.0
    whatsapp_tentativas_max: int = 5
    whatsapp_midia_retencao_horas: int = 24

    database_url: str = "postgresql://radialista:radialista@localhost:5433/radialista"
    redis_url: str = "redis://localhost:6379/0"
    # Redis (F3, item 6 da docs/auditoria.md): timeouts do cliente e pausa do disjuntor do estado de sessão do ao vivo
    # (app.config.redis_client.redis_sessao). Com o Redis fora, /proxima segue sem memória em vez de travar.
    redis_connect_timeout_s: float = 0.5
    redis_socket_timeout_s: float = 1.0
    redis_health_check_s: int = 30
    redis_pausa_apos_falha_s: float = 15.0
    # Cache global da classificação por LLM de bloco customizado (item 9 da docs/auditoria.md, D18 da F6): TTL
    # renovado a cada gravação e teto de entradas (passado o teto, o hash recomeça).
    cache_categoria_bloco_ttl_s: int = 30 * 24 * 60 * 60
    cache_categoria_bloco_max: int = 5000

    # Sem default de proposito: segredo fraco/publico no repo permitiria forjar
    # token de qualquer conta. Gere com: openssl rand -hex 32
    jwt_secret: str
    jwt_expire_minutes: int = 60 * 24 * 7

    frontend_url: str = "http://localhost:3000"
    # Origens extras liberadas no CORS alem de frontend_url (ex.: tunel ngrok em dev),
    # separadas por virgula. Vazio = so' frontend_url (e variante localhost/127.0.0.1).
    cors_extra_origins: str = ""
    funnel_origins: str = "https://locufybr.com,https://www.locufybr.com,http://localhost:3010,http://127.0.0.1:3010"

    stripe_secret_key: str = ""
    stripe_price_id_flex: str = ""
    # Sem default de proposito: stripe.Webhook.construct_event verifica a assinatura
    # calculando HMAC com esse valor como chave -- string vazia e' uma chave conhecida,
    # entao um segredo vazio deixa QUALQUER payload forjavel (atacante so' calcula o HMAC
    # com chave vazia). Ver app/billing/router.py::webhook_stripe.
    stripe_webhook_secret: str

    youtube_api_key: str = ""

    # yt-dlp (cortes de música): em IP de datacenter o YouTube pede login ("not a bot"). Opcionais, desligados por padrão.

    ytdlp_cookies_file: str = ""

    ytdlp_proxy: str = ""

    # Client Credentials Flow (developer.spotify.com/dashboard) -- usado so' pra descobrir
    # faixas oficiais por genero (app/live/spotify.py), nunca pra tocar audio. Vazio desativa
    # a integracao e o fluxo cai pro comportamento anterior (sugestao via LLM).
    spotify_client_id: str = ""
    spotify_client_secret: str = ""

    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""
    # V4: na escuta às cegas (docs/benchmarks/2026-11-23-entrega-voz), mesmas vozes, nota 4,17
    # contra 2,17 do v3 em entonação, pronúncia e ritmo, pelo mesmo preço por caractere.
    # v3 e Flash continuam disponíveis via ELEVENLABS_MODEL ou pela combinação do programa.
    elevenlabs_model: str = "eleven_v4"

    # Modelos econômicos podem ser avaliados sem trocar a voz de clientes existentes.
    llm_model: str = "claude-sonnet-5-5"
    llm_classification_model: str = "claude-haiku-4-5"
    # Modelo mais barato para as falas curtas do ao vivo (anúncio de música, identificação, retomada, chamada de
    # ouvinte), que só reescrevem dados já dados no prompt. Vazio = mesmo modelo de `llm_model` (comportamento atual).
    # Só ligar depois do A/B de qualidade (docs/plano-reducao-custo-flashback.md, passo 7).
    llm_model_falas_curtas: str = ""
    llm_categorias_falas_curtas: list[str] = ["musica", "identificacao", "retomada", "chamada_ouvinte"]
    # Prefixos dinâmicos sem hits custariam mais por escrita. Ativar só com
    # repetição medida; o cache de classificações estáveis independe desta opção.
    llm_prompt_cache: bool = False
    ia_cache_habilitado: bool = True
    ia_cache_ttl_segundos: int = 86400
    # Tetos operacionais compartilhados por credencial, não cotas prometidas pelo provedor.
    # Ajustar pelos limites reais do Console; 0 desativa somente a métrica RPM/tokens.
    ia_limites_provedores: dict[str, dict[str, int]] = {
        "tts": {"concorrencia": 2}, "stt": {"concorrencia": 4}, "music": {"concorrencia": 1},
        "llm": {"concorrencia": 4, "rpm": 30, "entrada": 40000, "saida": 8000},
    }
    # Overrides por pool: ex. {"llm:claude-opus-5": {"rpm": 100, "entrada": 200000}}.
    ia_limites_por_pool: dict[str, dict[str, int]] = {}
    ia_fila_max: int = 128
    ia_fila_espera_s: float = 8.0
    ia_llm_timeout_s: float = 25.0
    ia_retentativas: int = 3
    ia_busca_reserva_tokens: int = 16000
    ia_imagem_reserva_tokens: int = 8192
    live_prewarm_workers: int = 2
    live_prewarm_pendentes: int = 4
    # Desligado por padrão: ligado, toda geração exige tarifa publicada (senão 503) e
    # plano ativo (trial recebe 402). Ligar por env só com GET
    # /billing/admin/tarifas/pendentes vazio no ambiente.
    ia_medicao_habilitada: bool = False
    # Bloqueio conservador por conta; false permite implantação em observação.
    # Os valores são tetos operacionais configuráveis, não promessa de margem.
    ia_orcamento_bloquear: bool = False
    ia_orcamentos_brl: dict[str, float] = {"starter": 79.2, "growth": 139.2, "professional": 259.2}
    ia_cambio_brl_usd: float = 5.5
    ia_reserva_fracao: float = 0.15
    # Limite financeiro inicial de cada conta; o cliente ajusta em /billing. Sem ele, a
    # conta recém-assinada receberia 402 em toda geração até configurar um valor.
    ia_limite_padrao_brl: float = 300.0
    # Operação sem conclusão após este prazo vira falha absorvida (custo interno) no
    # fechamento, em vez de manter a fatura em rascunho indefinidamente.
    ia_operacao_abandonada_minutos: int = 60
    # Combinações texto + voz oferecidas (ids em app/billing/combinacoes.py, nesta ordem).
    # As com Haiku mostram ao cliente a limitação de fidelidade medida nas avaliações
    # (docs/benchmarks/2026-09-25-combinacoes); remova daqui para deixar de oferecer.
    # Plano único (01/12/2026): o cliente não escolhe modelo. Os demais ids seguem definidos em combinacoes.py.
    ia_combinacoes: list[str] = ["locufy"]
    # Modelos do plano único. O texto vale para todas as falas (a divisão em modelo principal e econômico acabou);
    # a voz é a Eleven v4.
    plano_modelo_texto: str = "claude-sonnet-5-5"
    plano_modelo_voz: str = "eleven_v4"
    ia_tarifas_llm: dict[str, list[float]] = {
        "claude-opus-5": [5, 25], "claude-sonnet-5": [2, 10], "claude-haiku-4-5": [1, 5],
        # Modelos 5.5 (tabela pública de 11/2026): só entram em uso por configuração, depois do A/B de qualidade.
        "claude-opus-5-5": [4, 20], "claude-sonnet-5-5": [2, 10], "claude-haiku-5-5": [0.10, 0.50],
    }
    # Leitura de cache como fração da tarifa de entrada (padrão 0,1); nos modelos 5.5 é 0,05.
    ia_coef_cache_leitura: dict[str, float] = {"claude-opus-5-5": 0.05, "claude-sonnet-5-5": 0.05}
    ia_tarifas_tts: dict[str, float] = {
        "eleven_v3": 0.10, "eleven_multilingual_v2": 0.10, "eleven_flash_v2_5": 0.05,
        # Preço cheio da API = v3 e Flash (o desconto de lançamento acaba em 2026-10-12).
        "eleven_v4": 0.10, "eleven_v4_turbo": 0.05,
    }
    # Custo do provedor por mil caracteres (elevenlabs.io/pricing/api, conferido em 02/12/2026). Só para relatório
    # de custo; o preço ao cliente continua saindo de `ia_tarifas_tts`/tarifa publicada. Confirmar na fatura.
    ia_custo_tts: dict[str, float] = {
        "eleven_v3": 0.08, "eleven_multilingual_v2": 0.08, "eleven_flash_v2_5": 0.04,
        "eleven_v4": 0.08, "eleven_v4_turbo": 0.04,
    }
    # Duração real da fala (F2, app.live.orcamento e app.live.ritmo_voz). Hipóteses de projeto:
    # o ritmo padrão (palavras/min) é o centro da faixa 130-160 da pesquisa (§5, skill
    # referencia-radio); por modelo, a média medida em docs/benchmarks/2026-10-08-eleven-v4. A
    # calibração por voz (tabela ritmos_voz) substitui os dois depois de algumas falas medidas.
    fala_wpm_padrao: float = 150
    fala_wpm_padrao_por_modelo: dict[str, float] = {
        "eleven_v3": 162, "eleven_v4": 158, "eleven_v4_turbo": 158, "eleven_flash_v2_5": 171,
    }
    # Acima de (1 + tolerância) x máximo: uma reescrita mais curta antes do TTS; acima de
    # (1 + teto) x máximo, medido depois do TTS: encurta por frases (nunca acelera a voz).
    fala_tolerancia_orcamento: float = 0.15
    fala_teto_orcamento: float = 0.30
    fala_pausa_explicita_s: float = 1.2      # "......" vira [pause], ~1,2-1,5 s medidos no v3/v4
    fala_pausa_entre_linhas_s: float = 0.28  # espelho de frontend-painel/lib/continuidadeAudio.ts
    fala_calibracao_min_amostras: int = 5
    fala_calibracao_max_amostras: int = 200  # acima disso as somas caem pela metade
    fala_calibracao_min_palavras: int = 8
    fala_calibracao_min_segundos: float = 2.0
    fala_calibracao_wpm_faixa: tuple[float, float] = (80, 320)
    # Validador pós-geração (F3, app.live.validacao_fala): "corrigir" reescreve (dentro da reescrita única) e tira a
    # frase com música anunciada sem confirmação; "avisar" só registra no log e na resposta (decisão D2).
    validacao_musica_modo: Literal["corrigir", "avisar"] = "corrigir"
    # F4 (decisão D12): modo por regra, para ligar "avisar" só no detector que der falso positivo com LLM real.
    # Promessa sem evento (app.live.promessas) e participação (app.live.participacao: pedido não selecionado,
    # ouvinte inexistente, mensagem simulada, pedido que some da fala).
    validacao_promessa_modo: Literal["corrigir", "avisar"] = "corrigir"
    validacao_participacao_modo: Literal["corrigir", "avisar"] = "corrigir"
    # F5 (D7): afirmação de dado sem fonte ou vencido (app.dados.checagem: temperatura, tempo, trânsito, placar,
    # promoção). Um campo para as duas regras, "avisar" se o detector der falso positivo com LLM real.
    validacao_dados_modo: Literal["corrigir", "avisar"] = "corrigir"
    # "Aqui" com nome de bairro que não é o da rádio (app.localizacao: "aqui na Pomerânia" numa rádio do Centro).
    validacao_local_modo: Literal["corrigir", "avisar"] = "corrigir"
    validacao_vazamento_modo: Literal["corrigir", "avisar"] = "corrigir"
    # F7 (reescrita opcional de oralidade, app.live.oralidade): "desligado" (padrão, nada muda); "avisar" só registra
    # no log; "reescrever" põe o aviso nas instruções da reescrita única que já existe. Não cria chamada ao LLM:
    # continua no máximo de duas por fala. Ligar só com aprovação, porque a reescrita aumenta o custo.
    oralidade_modo: Literal["desligado", "avisar", "reescrever"] = "desligado"
    # Fala que o encurtamento ou o validador deixaram abaixo de (fração x mínimo do orçamento) não vai ao ar: vira só
    # música ou a reorientação neutra. 0 desliga.
    validacao_fala_minimo_fracao: float = 1.0
    ia_stt_usd_hora: float = 0.40  # Hipótese scribe_v1: substituir pela tarifa contratada.
    ia_music_usd_minuto: float = 0.15

    # Fala do locutor sobre a introdução da música ("ramp" de rádio, ver app/live/audio_analysis.py::
    # obter_inicio_vocal e lib/falaSobreIntro.ts no painel). O início do vocal vem de uma transcrição (Scribe) de
    # ~70 s da faixa, uma vez por música (cache de 30 dias): ~US$ 0,008 por música nova. Desligado = o locutor
    # sempre fala antes da música, como antes.
    ramp_musica_habilitado: bool = True
    ramp_musica_stt_modelo: str = "scribe_v2"

    # Trilha instrumental das vinhetas geradas por programa (ver app/vinhetas/trilha.py) via
    # ElevenLabs Music API. Desligado = pula direto pro banco local de trilhas livres.
    vinheta_trilha_ia_habilitada: bool = True
    elevenlabs_music_model: str = "music_v1"

    # Diretorio (local, relativo ou absoluto) onde ficam os arquivos enviados pelo usuario
    # (ex.: audio de patrocinadores -- app/patrocinadores/router.py) quando storage_backend=local.
    upload_dir: str = "uploads"

    # Backend de armazenamento dos arquivos enviados: "local" (disco, dev) ou "s3" (AWS, producao).
    storage_backend: str = "local"
    # Bucket S3 (obrigatorio se storage_backend=s3). Credenciais nao ficam aqui: o boto3 resolve
    # sozinho via AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY, ~/.aws/credentials ou IAM role.
    aws_s3_bucket: str = ""
    aws_region: str = "us-east-1"
    # Endpoint alternativo (ex.: LocalStack/MinIO pra testar S3 localmente). Vazio = AWS de verdade.
    aws_s3_endpoint_url: str = ""

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "Locufy <no-reply@locufybr.com>"

    # Monitoramento de erros (sentry.io) -- deixe vazio pra desativar (dev local).
    sentry_dsn: str = ""
    sentry_environment: str = "development"
    # Fracao de requests com tracing de performance (0.0 a 1.0) -- 0 manda so' erros,
    # sem overhead de tracing. Sentry cobra por evento de trace, entao comeca conservador.
    sentry_traces_sample_rate: float = 0.0
    # Manda logging.warning/error/etc pro Sentry Logs (busca/alerta por log, nao so' por excecao).
    sentry_enable_logs: bool = True

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
