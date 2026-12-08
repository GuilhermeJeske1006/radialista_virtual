from app.models.account import Account
from app.models.gravacao_programa import GravacaoPrograma
from app.models import canal_whatsapp  # noqa: F401 -- registra tabelas do canal
from app.models.esportes import EdicaoEsportiva, FonteEsportiva, PerfilEsportivo
from app.models.assunto import Assunto
from app.models.assunto_programa import AssuntoPrograma
from app.models.biblioteca_audio import BibliotecaAudioItem
from app.models.categoria_vinheta import CategoriaVinheta
from app.models.compra_excedente import CompraExcedente
from app.models.convite_usuario import ConviteUsuario
from app.models.fila_ao_vivo import FilaAoVivo
from app.models.fonte_noticia import FonteNoticia
from app.models.geracao_ia import GeracaoIA
from app.models.interaction_log import InteractionLog
from app.models.musica import Musica
from app.models.musica_historico import MusicaHistorico
from app.models.noticia import Noticia
from app.models.noticia_historico import NoticiaHistorico
from app.models.notificacao import Notificacao
from app.models.password_reset_token import PasswordResetToken
from app.models.patrocinador import Patrocinador
from app.models.programa import Programa
from app.models.programa_radialista import ProgramaRadialista
from app.models.programa_vinheta import ProgramaVinheta
from app.models.promessa_no_ar import PromessaNoAr
from app.models.as_run_evento import AsRunEvento
from app.models.fala_em_revisao import FalaEmRevisao
from app.models.radio_config import RadioConfig
from app.models.super_admin import SuperAdmin
from app.models.tema_historico import TemaHistorico
from app.models.trilha_vinheta import TrilhaVinheta
from app.models.usuario import Usuario
from app.models.voz_clonada import VozClonada
from app.models.perfil_voz import ConfiguracaoVoz, MetadadosVoz, RitmoVoz

__all__ = [
    "GravacaoPrograma",
    "Account",
    "EdicaoEsportiva",
    "FonteEsportiva",
    "PerfilEsportivo",
    "Usuario",
    "ConviteUsuario",
    "RadioConfig",
    "InteractionLog",
    "Musica",
    "MusicaHistorico",
    "Notificacao",
    "FilaAoVivo",
    "Programa",
    "ProgramaRadialista",
    "ProgramaVinheta",
    "PromessaNoAr",
    "AsRunEvento",
    "FalaEmRevisao",
    "PasswordResetToken",
    "Patrocinador",
    "VozClonada",
    "ConfiguracaoVoz",
    "MetadadosVoz",
    "RitmoVoz",
    "CompraExcedente",
    "BibliotecaAudioItem",
    "CategoriaVinheta",
    "SuperAdmin",
    "TemaHistorico",
    "FonteNoticia",
    "Noticia",
    "NoticiaHistorico",
    "Assunto",
    "AssuntoPrograma",
    "GeracaoIA",
    "TrilhaVinheta",
    "ConversaOuvinte",
    "MensagemOuvinte",
    "FunnelEvent",
    "TarifaIA",
    "ContaConsumo",
    "UsoIA",
    "FaturaConsumo",
    "EventoCobranca",
]

from app.models.conversa_ouvinte import ConversaOuvinte

from app.models.mensagem_ouvinte import MensagemOuvinte

from app.funnel.service import FunnelEvent

from app.models.consumo_flex import TarifaIA, ContaConsumo, UsoIA, FaturaConsumo, EventoCobranca
