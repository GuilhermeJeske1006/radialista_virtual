import io
import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from pydantic import BaseModel
from pydub import AudioSegment
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_account
from app.db.database import get_db
from app.models.account import Account
from app.models.biblioteca_audio import BibliotecaAudioItem
from app.models.categoria_vinheta import CategoriaVinheta
from app.storage import get_storage
from app.vinhetas.politica import PAPEIS_VINHETA, inferir_papel_por_categoria
from app.vinhetas.servico import excluir_vinhetas

logger = logging.getLogger("radialista.biblioteca_audio")

router = APIRouter(prefix="/biblioteca-audio", tags=["biblioteca-audio"])

_TAMANHO_MAXIMO_BYTES = 15 * 1024 * 1024

# Extensao (em minusculo) -> media type usado tanto pra validar upload quanto pra servir o arquivo.
_EXTENSOES_PERMITIDAS = {
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
}


class BibliotecaAudioItemResponse(BaseModel):
    id: int
    nome: str
    categoria_id: int | None
    audio_nome_original: str | None
    duracao_segundos: int | None
    cor: str | None
    ordem: int
    ativo: bool
    # Vinheta gerada por programa (ver app/vinhetas/) -- upload manual vem origem="manual",
    # status="pronta" e o resto nulo.
    programa_id: int | None = None
    papel: str | None = None
    texto: str | None = None
    status: str = "pronta"
    origem: str = "manual"
    uso: str = "generica"

    model_config = {"from_attributes": True}


USOS_VALIDOS = ("generica", "promocao")


def _buscar_item(db: Session, account: Account, item_id: int) -> BibliotecaAudioItem:
    item = db.query(BibliotecaAudioItem).filter_by(id=item_id, account_id=account.id).first()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item da biblioteca nao encontrado")
    return item


def _buscar_categoria(db: Session, account: Account, categoria_id: int | None) -> CategoriaVinheta | None:
    if categoria_id is None:
        return None
    categoria = db.query(CategoriaVinheta).filter_by(id=categoria_id, account_id=account.id).first()
    if categoria is None or categoria.tipo != "biblioteca":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Categoria invalida")
    return categoria


def _validar_papel(papel: str | None) -> str | None:
    if papel is None or not papel.strip():
        return None
    limpo = papel.strip().lower()
    if limpo not in PAPEIS_VINHETA:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Papel de vinheta invalido")
    return limpo


def _duracao_segundos(conteudo: bytes) -> int | None:
    try:
        segmento = AudioSegment.from_file(io.BytesIO(conteudo))
        return round(segmento.duration_seconds)
    except Exception:
        logger.warning("Falha ao calcular duracao do audio da biblioteca", exc_info=True)
        return None


async def _ler_e_validar_audio(arquivo: UploadFile) -> tuple[str, bytes, str]:
    """Valida extensao, conteudo e limite de 15MB antes de gravar no storage."""
    nome_original = arquivo.filename or ""
    extensao = Path(nome_original).suffix.lower()
    if extensao not in _EXTENSOES_PERMITIDAS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Formato de audio nao suportado ({nome_original or 'sem nome'}). Use: {', '.join(_EXTENSOES_PERMITIDAS)}",
        )

    conteudo = await arquivo.read()
    if not conteudo:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Arquivo de audio vazio ({nome_original or 'sem nome'})",
        )
    if len(conteudo) > _TAMANHO_MAXIMO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Arquivo de audio maior que 15MB ({nome_original or 'sem nome'})",
        )

    return extensao, conteudo, nome_original


def _gravar_audio_validado(
    extensao: str, conteudo: bytes, nome_original: str, account_id: int
) -> tuple[str, str, int | None]:
    nome_arquivo = f"{uuid.uuid4().hex}{extensao}"
    audio_path = f"biblioteca_audio/{account_id}/{nome_arquivo}"
    get_storage().save(audio_path, conteudo)
    duracao = _duracao_segundos(conteudo)
    return audio_path, (nome_original or nome_arquivo), duracao


async def _salvar_audio(arquivo: UploadFile, account_id: int) -> tuple[str, str, int | None]:
    """Valida e grava o arquivo no disco. Devolve (audio_path relativo, nome original, duracao_segundos)."""
    extensao, conteudo, nome_original = await _ler_e_validar_audio(arquivo)
    return _gravar_audio_validado(extensao, conteudo, nome_original, account_id)


def _remover_audio(audio_path: str | None) -> None:
    if not audio_path:
        return
    get_storage().delete(audio_path)


@router.get("", response_model=list[BibliotecaAudioItemResponse])
def listar_itens(
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    return (
        db.query(BibliotecaAudioItem)
        .filter_by(account_id=account.id)
        .order_by(BibliotecaAudioItem.categoria_id, BibliotecaAudioItem.ordem, BibliotecaAudioItem.nome)
        .all()
    )


@router.post("", response_model=list[BibliotecaAudioItemResponse], status_code=status.HTTP_201_CREATED)
async def criar_item(
    nome: str | None = Form(None),
    categoria_id: int | None = Form(None),
    cor: str | None = Form(None),
    uso: str = Form("generica"),
    papel: str | None = Form(None),
    arquivos: list[UploadFile] = File(...),
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    if not arquivos:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nenhum arquivo de audio enviado")
    if uso not in USOS_VALIDOS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uso invalido")

    categoria = _buscar_categoria(db, account, categoria_id)
    categoria_valida = categoria.id if categoria else None
    papel_valido = _validar_papel(papel)
    if papel_valido is None and categoria is not None:
        papel_valido = inferir_papel_por_categoria(categoria.nome)
    usar_nome_informado = bool(nome) and len(arquivos) == 1

    # Valida todos os arquivos antes de gravar no storage para nao deixar orfaos em falha parcial.
    validados = [await _ler_e_validar_audio(arquivo) for arquivo in arquivos]

    itens: list[BibliotecaAudioItem] = []
    for extensao, conteudo, nome_original in validados:
        nome_item = nome if usar_nome_informado else (Path(nome_original).stem or "Sem nome")
        item = BibliotecaAudioItem(
            account_id=account.id,
            nome=nome_item,
            categoria_id=categoria_valida,
            cor=cor or None,
            uso=uso,
            papel=papel_valido,
        )
        item.audio_path, item.audio_nome_original, item.duracao_segundos = _gravar_audio_validado(
            extensao, conteudo, nome_original, account.id
        )
        db.add(item)
        itens.append(item)

    db.commit()
    for item in itens:
        db.refresh(item)
    logger.info(
        "Itens de biblioteca de audio criados: ids=%s account_id=%s", [item.id for item in itens], account.id
    )
    return itens


@router.put("/{item_id}", response_model=BibliotecaAudioItemResponse)
async def atualizar_item(
    item_id: int,
    nome: str = Form(...),
    categoria_id: int | None = Form(None),
    cor: str | None = Form(None),
    ordem: int = Form(0),
    ativo: bool = Form(True),
    # Sem o campo, mantém o uso gravado: um save que não conhece `uso` não pode desfazer a marcação de promoção.
    uso: str | None = Form(None),
    # Mesmo princípio para `papel`: omitir preserva o valor atual; informar atualiza.
    papel: str | None = Form(None),
    arquivo: UploadFile | None = File(None),
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    item = _buscar_item(db, account, item_id)
    if uso is not None and uso not in USOS_VALIDOS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uso invalido")
    papel_valido = _validar_papel(papel) if papel is not None else None

    categoria = _buscar_categoria(db, account, categoria_id)
    item.nome = nome
    item.categoria_id = categoria.id if categoria else None
    item.cor = cor or None
    item.ordem = ordem
    item.ativo = ativo
    if uso is not None:
        item.uso = uso
    if papel is not None:
        item.papel = papel_valido

    if arquivo is not None:
        _remover_audio(item.audio_path)
        item.audio_path, item.audio_nome_original, item.duracao_segundos = await _salvar_audio(arquivo, account.id)

    db.commit()
    db.refresh(item)
    logger.info("Item de biblioteca de audio atualizado: id=%s account_id=%s", item.id, account.id)
    return item


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_item(
    item_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    item = _buscar_item(db, account, item_id)
    # Tira "vinheta:<id>" das estruturas e apaga voz seca/audio final junto.
    excluir_vinhetas(db, account.id, [item])
    db.commit()
    logger.info("Item de biblioteca de audio excluido: id=%s account_id=%s", item_id, account.id)


@router.get("/{item_id}/audio")
def obter_audio_item(
    item_id: int,
    account: Account = Depends(get_current_account),
    db: Session = Depends(get_db),
):
    item = _buscar_item(db, account, item_id)

    conteudo = get_storage().read(item.audio_path) if item.audio_path else None
    if conteudo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Arquivo de audio nao encontrado")

    media_type = _EXTENSOES_PERMITIDAS.get(Path(item.audio_path).suffix.lower(), "application/octet-stream")
    return Response(content=conteudo, media_type=media_type)
