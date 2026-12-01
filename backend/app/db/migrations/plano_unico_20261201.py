"""Migração de dados 20261201_01: todas as escolhas de modelo gravadas passam para o plano único (Locufy).

O cliente deixou de escolher modelo de texto e de voz (app.billing.combinacoes.plano_unico): um só locutor, com o
texto de `settings.plano_modelo_texto` e a voz `settings.plano_modelo_voz`. Escolhas antigas (Premium, Equilibrada,
Ágil, Essencial...) ficariam valendo para sempre, porque `modelo_efetivo` prefere a escolha gravada ao padrão.

Roda uma vez (controle em migracoes_consumo, como voz_v4_20261123). Sem tarifa vigente dos dois modelos do plano
não migra nem marca: a geração seria recusada (app.billing.flex.tarifa_atual); tenta de novo no próximo startup.
"""
import logging

from fastapi import HTTPException
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app.billing.combinacoes import PLANO_UNICO
from app.billing.flex import tarifa_atual
from app.config.settings import settings
from app.models.consumo_flex import ContaConsumo

VERSAO = "20261201_01_plano_unico"

logger = logging.getLogger("radialista.migracoes")


def _migrar(chave, escolha):
    if not isinstance(escolha, dict):
        return escolha
    nova = {**escolha, "texto": settings.plano_modelo_texto}
    if escolha.get("voz"):  # escolha sem voz (WhatsApp) continua sem voz
        nova["voz"] = settings.plano_modelo_voz
    if chave != "whatsapp":
        nova["combinacao"] = PLANO_UNICO
    return nova


def aplicar(engine) -> bool:
    """Devolve True quando alterou o banco."""
    tabelas = inspect(engine).get_table_names()
    if ContaConsumo.__tablename__ not in tabelas or "tarifas_ia" not in tabelas:
        return False
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE IF NOT EXISTS migracoes_consumo (versao VARCHAR(40) PRIMARY KEY)"))
        if conn.execute(text("SELECT versao FROM migracoes_consumo WHERE versao=:v"), {"v": VERSAO}).first():
            return False
    with Session(engine) as db:
        try:
            tarifa_atual(db, "llm", settings.plano_modelo_texto)
            tarifa_atual(db, "tts", settings.plano_modelo_voz)
        except HTTPException:
            logger.warning("migracao %s adiada: sem tarifa vigente dos modelos do plano único", VERSAO)
            return False
        alteradas = 0
        for conta in db.scalars(select(ContaConsumo)):
            modelos = {chave: _migrar(chave, escolha) for chave, escolha in (conta.modelos or {}).items()}
            if modelos != (conta.modelos or {}):
                conta.modelos = modelos
                alteradas += 1
        db.execute(text("INSERT INTO migracoes_consumo (versao) VALUES (:v)"), {"v": VERSAO})
        db.commit()
    logger.info("migracao %s: %s contas passaram para o plano único", VERSAO, alteradas)
    return True
