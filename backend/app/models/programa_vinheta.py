import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class ProgramaVinheta(Base):
    """Pool de vinhetas em rotação vinculadas a um programa por papel editorial.

    Permite compartilhar uma mesma vinheta da biblioteca entre vários programas sem
    duplicar o arquivo e sem empilhar todas as vinhetas na mesma volta de estrutura_blocos.
    """

    __tablename__ = "programa_vinhetas"
    __table_args__ = (
        UniqueConstraint("programa_id", "biblioteca_audio_id", "papel", name="uq_programa_vinheta_papel"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    programa_id: Mapped[int] = mapped_column(ForeignKey("programas.id"), index=True)
    biblioteca_audio_id: Mapped[int] = mapped_column(ForeignKey("biblioteca_audio_itens.id"), index=True)

    # abertura | passagem | ida_intervalo | volta_intervalo | encerramento
    papel: Mapped[str] = mapped_column(String, index=True)
    ordem: Mapped[int] = mapped_column(Integer, default=0)

    criado_em: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.datetime.now(datetime.timezone.utc)
    )
