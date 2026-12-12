"""Repetição limitada de transações curtas, sem chamadas externas ou geração paga."""
import logging
import time

from sqlalchemy.exc import DBAPIError

logger = logging.getLogger(__name__)


def repetir_transacao(db, operacao):
    for tentativa in range(3):
        try:
            return operacao()
        except DBAPIError as erro:
            codigo = getattr(erro.orig, "sqlstate", None) or getattr(erro.orig, "pgcode", None)
            db.rollback()
            if codigo not in {"40P01", "40001"} or tentativa == 2:
                raise
            logger.warning("transacao_repetida codigo=%s tentativa=%s", codigo, tentativa + 1)
            time.sleep(0.05 * (tentativa + 1))
