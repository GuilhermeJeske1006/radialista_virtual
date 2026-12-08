// Passagem de uma faixa para o bloco seguinte, conforme o tipo do final medido no catálogo
// (ver app/live/audio_analysis.py): num fade-out a faixa pode sair no ponto de passagem; final seco ou coda
// tocam como sempre, com a rampa curta antes do corte.

export type TipoFinal = "fade" | "seco" | "coda";

export const PASSAGEM = {
  INTERVALO_POSICAO_MS: 100,
  FADE_PADRAO_MS: 1500,
  // fade-out com a voz em seguida: a faixa some neste tempo, já por baixo do locutor
  CAUDA_SOB_VOZ_MS: 2500,
  // fade-out sem voz em seguida: sai pouco depois do ponto, com o fade começando nele
  SAIDA_APOS_PONTO_S: 1.5,
};

export type PlanoSaida = {
  // posição (s) em que a rampa de saída começa
  fadeAPartirS: number;
  fadeMs: number;
  // posição (s) em que o bloco segue adiante
  seguirEmS: number;
  // true: ao seguir, a faixa continua tocando a rampa (a voz entra por cima do final)
  deixarCauda: boolean;
};

export function planejarSaida(fimSegundos: number, tipoFinal: TipoFinal | null | undefined, vozEmSeguida: boolean): PlanoSaida {
  if (tipoFinal !== "fade") {
    return {
      fadeAPartirS: fimSegundos - PASSAGEM.FADE_PADRAO_MS / 1000,
      fadeMs: PASSAGEM.FADE_PADRAO_MS,
      seguirEmS: fimSegundos,
      deixarCauda: false,
    };
  }
  return vozEmSeguida
    ? { fadeAPartirS: fimSegundos, fadeMs: PASSAGEM.CAUDA_SOB_VOZ_MS, seguirEmS: fimSegundos, deixarCauda: true }
    : {
        fadeAPartirS: fimSegundos,
        fadeMs: PASSAGEM.FADE_PADRAO_MS,
        seguirEmS: fimSegundos + PASSAGEM.SAIDA_APOS_PONTO_S,
        deixarCauda: false,
      };
}

type BlocoSeguinte = {
  segmento: { tipo?: string; fala: string; video_id?: string | null; musicas?: { inicio_vocal_segundos?: number | null }[] };
  audioUrl: string | null;
  audiosFalas: { url: string | null }[] | null;
} | null | undefined;

// O próximo bloco começa por voz? Só então vale soltar o final desta faixa por baixo dele. Bloco desconhecido
// (ainda em preparo) não conta, nem fala que vai entrar por cima da introdução da própria música.
export function comecaPorVoz(proximo: BlocoSeguinte): boolean {
  if (!proximo) return false;
  const temAudio = Boolean(proximo.audioUrl) || Boolean(proximo.audiosFalas?.some((a) => a.url));
  if (!temAudio) return false;
  const { segmento } = proximo;
  if (!segmento.video_id) return true;
  const rampa = !proximo.audiosFalas?.length && segmento.musicas?.[0]?.inicio_vocal_segundos != null;
  return !rampa && segmento.fala.trim() !== "";
}
