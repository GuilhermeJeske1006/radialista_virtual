from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy.exc import DBAPIError

from app.db.repetir_transacao import repetir_transacao


def erro_sql(codigo):
    original = Exception("falha simulada")
    original.pgcode = codigo
    return DBAPIError(None, None, original)


def test_repete_apenas_transacao_abortada_com_rollback_e_limite(monkeypatch):
    monkeypatch.setattr("app.db.repetir_transacao.time.sleep", lambda _: None)
    db = SimpleNamespace(rollback=Mock())
    operacao = Mock(side_effect=[erro_sql("40P01"), "confirmado"])
    assert repetir_transacao(db, operacao) == "confirmado"
    assert operacao.call_count == 2
    assert db.rollback.call_count == 1
    operacao = Mock(side_effect=erro_sql("40001"))
    with pytest.raises(DBAPIError):
        repetir_transacao(db, operacao)
    assert operacao.call_count == 3


def test_nao_repete_outro_erro_sql():
    operacao = Mock(side_effect=erro_sql("23505"))
    with pytest.raises(DBAPIError):
        repetir_transacao(SimpleNamespace(rollback=Mock()), operacao)
    assert operacao.call_count == 1
