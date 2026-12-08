"""Configuracao global de testes.

Precisa rodar ANTES de qualquer import de app.* porque:
- app.config.settings.Settings() exige ANTHROPIC_API_KEY/WUZAPI_USER_TOKEN/JWT_SECRET
  (sem default de proposito, ver app/config/settings.py) -- setamos valores fake.
- app.config.redis_client cria o client Redis real no import (`redis.from_url(...)`) --
  trocamos por fakeredis pra nao depender de um Redis rodando durante os testes.
"""

import os
from types import SimpleNamespace

os.environ["ANTHROPIC_API_KEY"] = "test-anthropic-key"
os.environ["WUZAPI_USER_TOKEN"] = "test-wuzapi-user-token"
os.environ["WUZAPI_ADMIN_TOKEN"] = "test-wuzapi-admin-token"
os.environ["JWT_SECRET"] = "test-jwt-secret-not-for-prod"
os.environ["FRONTEND_URL"] = "http://localhost:3000"
os.environ["STRIPE_SECRET_KEY"] = "sk_test_fake"
os.environ["STRIPE_WEBHOOK_SECRET"] = "whsec_test_fake"
os.environ["ELEVENLABS_API_KEY"] = ""
os.environ["ELEVENLABS_MODEL"] = "eleven_v4"
os.environ["LLM_MODEL"] = "claude-sonnet-5-5"
os.environ["LLM_CLASSIFICATION_MODEL"] = "claude-haiku-4-5"
os.environ["IA_MEDICAO_HABILITADA"] = "false"
os.environ["IA_ORCAMENTO_BLOQUEAR"] = "false"
os.environ["YOUTUBE_API_KEY"] = ""
os.environ["SPOTIFY_CLIENT_ID"] = ""
os.environ["SPOTIFY_CLIENT_SECRET"] = ""
# Sem isso, SENTRY_DSN/SENTRY_ENVIRONMENT reais no shell de quem roda os testes vazam pra
# dentro do processo -- main.py inicializa o SDK de verdade e cada falha de teste manda um
# evento pro Sentry de producao, marcado como "production". "" desativa o SDK (ver main.py).
os.environ["SENTRY_DSN"] = ""
os.environ["SENTRY_ENVIRONMENT"] = "test"
# Mesmo motivo: STORAGE_BACKEND=s3 no .env de quem roda faria os testes gravarem/lerem no bucket
# real (ou falharem sem credencial). Testes de upload apontam upload_dir pra um tmp_path.
os.environ["STORAGE_BACKEND"] = "local"

import fakeredis
import redis as redis_module

redis_module.from_url = lambda *args, **kwargs: fakeredis.FakeStrictRedis(decode_responses=True)

import pytest  # noqa: E402 -- precisa vir depois do os.environ/fakeredis acima
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import app.models  # noqa: F401, E402 -- registra todas as tabelas no Base.metadata
from app.auth.security import criar_token, hash_senha  # noqa: E402
from app.db.database import Base, get_db  # noqa: E402
from app.models.account import Account  # noqa: E402
from app.models.usuario import Usuario  # noqa: E402


@pytest.fixture(autouse=True)
def _redis_limpo():
    """Fakeredis e' um singleton de processo (criado uma vez no import de
    app.config.redis_client) -- sem isso, rate limit/cache de um teste vazaria pro proximo."""
    from app.config.redis_client import redis_client

    redis_client.flushall()
    yield
    redis_client.flushall()


@pytest.fixture(autouse=True)
def _pesquisa_noticias_sem_rede(monkeypatch):
    monkeypatch.setattr(
        "app.llm.noticias._client.messages.create",
        lambda **kwargs: SimpleNamespace(stop_reason="end_turn", content=[]),
    )


@pytest.fixture(autouse=True)
def _clima_sem_rede(monkeypatch):
    """F5: o ao vivo lê o clima da cidade da conta (app.weather.client.obter_leitura_clima). Sem isto, qualquer
    teste com `cidade` preenchida iria ao Open-Meteo. Só as URLs do Open-Meteo falham; o resto de httpx.get segue
    igual. Teste que precisa da resposta (tests/test_weather_client.py) troca httpx.get com o próprio monkeypatch."""
    import httpx

    original = httpx.get

    def _get(url, *args, **kwargs):
        if "open-meteo.com" in str(url):
            raise httpx.ConnectError("clima sem rede nos testes")
        return original(url, *args, **kwargs)

    monkeypatch.setattr(httpx, "get", _get)


@pytest.fixture(autouse=True)
def _classificar_tema_fala_mockado(monkeypatch):
    """Bloco comentario/noticia em /live/.../proxima dispara _registrar_tema_em_background (ver
    app.live.router) -- uma thread solta, fora do ciclo de vida do request, que chama
    classificar_tema_fala (LLM real). Sem mock por padrao, um teste que esqueceu de mockar isso
    bate a API da Anthropic de verdade (com a key fake deste conftest) numa thread em segundo
    plano: a excecao so' vira um log de warning (a thread engole tudo), entao o teste passa do
    mesmo jeito, mas a suite fica lenta/flaky e depende de rede. Teste que precisa de um retorno
    especifico ainda pode sobrescrever com seu proprio monkeypatch.setattr (roda depois deste
    fixture, vale por cima)."""
    monkeypatch.setattr("app.live.router.classificar_tema_fala", lambda texto: "")


class _SessaoSemClose:
    def __init__(self, sessao):
        self._sessao = sessao

    def close(self):
        pass

    def __getattr__(self, nome):
        return getattr(self._sessao, nome)


@pytest.fixture(autouse=True)
def _musicas_citadas_sem_llm(monkeypatch):
    """Toda fala do ao vivo passa pelo extrator de musicas citadas (ver _musicas_citadas_na_fala
    em app.live.router) -- LLM real por padrao. Teste que precisa de citacao sobrescreve."""
    monkeypatch.setattr("app.live.router.extrair_musicas_citadas", lambda fala, ja_tocadas=None: [])


@pytest.fixture(autouse=True)
def _genero_de_artista_sem_llm(monkeypatch):
    """Toda musica escolhida automaticamente (e todo artista da busca Spotify por genero) passa
    pela checagem de genero via LLM (ver itens_fora_do_genero em app.llm.client) -- por padrao
    nada fica fora do genero. Teste que precisa da checagem sobrescreve."""
    monkeypatch.setattr("app.live.router.itens_fora_do_genero", lambda itens, generos: set())
    monkeypatch.setattr("app.live.spotify.itens_fora_do_genero", lambda itens, generos: set())


@pytest.fixture(autouse=True)
def _texto_vinhetas_sem_llm(monkeypatch):
    """Criar programa gera o texto das vinhetas via LLM (app.vinhetas.gerador) -- por padrao cai
    no template local sem rede. Teste que precisa do LLM sobrescreve com o proprio monkeypatch."""

    def _falha(*args, **kwargs):
        raise RuntimeError("LLM desligado nos testes")

    monkeypatch.setattr("app.vinhetas.gerador.gerar_configuracao", _falha)


@pytest.fixture(autouse=True)
def _sem_api_anthropic(monkeypatch):
    """Nenhum teste fala com a API da Anthropic (chave real no .env gastaria e travaria a suíte). Toda chamada
    `messages.create` levanta APIConnectionError -- o mesmo erro de rede que o código já trata e cai no fallback.
    Teste que precisa de resposta do LLM stuba a função de alto nível, como já fazia."""
    import anthropic
    import httpx

    def _sem_rede(self, *args, **kwargs):
        raise anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))

    monkeypatch.setattr(anthropic.resources.messages.Messages, "create", _sem_rede)


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    testing_session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = testing_session_local()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db_session, monkeypatch):
    """TestClient sem `with` de proposito -- nao dispara o startup event de app.main
    (que faria Base.metadata.create_all contra o Postgres real de settings.database_url).
    As rotas so' usam o banco via Depends(get_db), que sobrescrevemos abaixo."""
    from app.main import app

    def _override_get_db():
        yield db_session

    # Job de audio das vinhetas (BackgroundTasks, roda sincrono dentro do TestClient) abre a
    # propria sessao -- aponta pra mesma sessao de teste, sem fechar ela no fim do job.
    monkeypatch.setattr("app.vinhetas.servico._abrir_sessao", lambda: _SessaoSemClose(db_session))

    app.dependency_overrides[get_db] = _override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def account_factory(db_session):
    def _criar(email: str = "user@example.com", senha: str = "senha12345", **kwargs) -> Account:
        account = Account(**kwargs)
        db_session.add(account)
        db_session.flush()

        usuario = Usuario(email=email, senha_hash=hash_senha(senha), account_id=account.id, role="admin")
        db_session.add(usuario)
        db_session.commit()
        db_session.refresh(account)
        return account

    return _criar


@pytest.fixture()
def account(account_factory) -> Account:
    return account_factory()


@pytest.fixture()
def usuario_factory(db_session):
    def _criar(account_id: int, email: str, senha: str = "senha12345", role: str = "membro", **kwargs) -> Usuario:
        usuario = Usuario(email=email, senha_hash=hash_senha(senha), account_id=account_id, role=role, **kwargs)
        db_session.add(usuario)
        db_session.commit()
        db_session.refresh(usuario)
        return usuario

    return _criar


@pytest.fixture()
def auth_headers(db_session):
    def _headers(account_id: int) -> dict:
        usuario = db_session.query(Usuario).filter_by(account_id=account_id, role="admin").first()
        return {"Authorization": f"Bearer {criar_token(usuario.id)}"}

    return _headers


@pytest.fixture(autouse=True)
def _metadados_voz_sem_rede(monkeypatch):
    """Metadados remotos são simulados; testes específicos podem sobrescrever."""
    monkeypatch.setattr("app.tts.profiles.obter_metadados_voz", lambda voz_id: None)
