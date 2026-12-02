"""Repertório grande não vai inteiro para o LLM: a seleção é feita em código e a lista só custaria tokens."""
import datetime

from app.llm.intent import classificar_intencao
from app.llm.prompt_builder import montar_system_prompt
from app.live import musical_curado
from app.models.programa import Programa
from app.models.radio_config import RadioConfig

OBRAS = [f"{artista} - {titulo}" for artista, titulo in musical_curado.RESERVA]


def _programa(perfil="flashback", obras=OBRAS):
    return Programa(nome="Flashback", perfil_programacao=perfil, generos_musicais=["flashback"],
                    musicas_permitidas=list(obras), horario_inicio=datetime.time(12), horario_fim=datetime.time(14))


def test_prompt_do_locutor_resume_repertorio_grande(db_session, account):
    radio = RadioConfig(account_id=account.id, nome_locutor="Rick")
    db_session.add(radio)
    db_session.flush()
    programa = _programa()
    programa.radio_config_id = radio.id
    db_session.add(programa)
    db_session.commit()
    prompt = montar_system_prompt(account, radio, programa)
    assert f"repertório curado da rádio com {len(OBRAS)} obras" in prompt
    assert "Girls Just Want to Have Fun" not in prompt


def test_lista_curta_continua_inteira():
    assert musical_curado.repertorio_para_prompt(_programa(obras=["Cher - Believe"])) == "Cher - Believe"


def test_classificador_recebe_artistas_e_nao_as_obras(monkeypatch):
    visto = {}

    def falso(system, user):
        visto["system"] = system
        return '{"acao": "guardar", "musica_query": null, "natureza": "outro"}'

    monkeypatch.setattr("app.llm.intent.gerar_classificacao", falso)
    classificar_intencao(RadioConfig(nome_locutor="Rick", timezone="America/Sao_Paulo"), _programa(), "oi")
    assert "Cyndi Lauper" in visto["system"]
    assert "Girls Just Want to Have Fun" not in visto["system"]
    assert visto["system"].count("Michael Jackson") == 1
