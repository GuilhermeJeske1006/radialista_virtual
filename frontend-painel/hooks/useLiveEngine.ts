"use client";

import { informarBloco, cancelarBloco, identidadePlayer, limparSinalDoPlayer, type DiagnosticoPlayer } from "../lib/blocosReproduzidos";
import { criarCamaArquivo, type CamaArquivo } from "../lib/camaArquivo";
import { PASSAGEM, comecaPorVoz, planejarSaida, type PlanoSaida, type TipoFinal } from "../lib/passagem";
import { limiteMusicaMs } from "../lib/limiteMusica";
import { confirmarParticipacao } from "../lib/participacoes";
import { relatarAsRun, statusAsRunDoBloco, type ResultadoBloco } from "../lib/asRun";
import { esperarTransicao, pausaAntesDoBloco, reproduzirGrupoDeFalas } from "../lib/continuidadeAudio";
import { FALA_SOBRE_INTRO, medirDuracaoAudio, planejarFalaSobreIntro, type PlanoFalaSobreIntro } from "../lib/falaSobreIntro";
import { FilaPreparo } from "../lib/filaPreparo";
import { RecuperacaoAoVivo } from "../lib/recuperacaoAoVivo";
import { EVENTO_SESSAO_AO_VIVO, protegerSessaoAoVivo, sessaoAoVivoPendente } from "../lib/sessaoAoVivo";

// IA sem saldo no provedor: tenta de novo só depois de 60 s (o backend ainda tem o disjuntor de 2 a 15 min).
const ESPERA_IA_SEM_CREDITO_MS = 60_000;
import { inicioAEnviar, medirDesvio, proximoInicioBruto } from "../lib/relogioAoVivo";

import { useEffect, useRef, useState } from "react";
import { sondarAutoplayComSom as sondarAutoplay } from "../lib/autoplay";
import { apiFetch, apiFetchBlob, apiFetchBlobComTimeout, apiFetchComTimeout, ApiError } from "../lib/api";
import { setRadialistaAtualId } from "../lib/radialistas";
import { falaReservaNeutra } from "../lib/reservaNeutra";
import { capturaDeAbaSuportada, iniciarGravacaoAba, GravacaoAba } from "../lib/gravacaoAba";
import { ehMusical, roteiroDoFormato } from "../lib/formatoPrograma";
import { Radialista, Programa, RadioConta } from "../lib/types";
import {
  AudioFala,
  EstagioAoVivo,
  LiveProgramResponse,
  MusicaBloco,
  ProgramaOpcao,
  ProgramSegment,
  SegmentoPreparado,
  TentativaFaixa, Silencio,
} from "../lib/liveTypes";

declare global {
  interface Window {
    YT: any;
    onYouTubeIframeAPIReady: () => void;
  }
}

const INTERVALO_PROGRAMA_MS = 0;
// Falha inesperada ao preparar um bloco (ver catch em gerarProximaFala) não pode matar a
// transmissão antes do horario_fim -- so' espera um pouco (nao martela o backend quebrado a
// cada tick) e tenta de novo, com a musica de fundo tocando sozinha nesse meio-tempo.
const INTERVALO_RETENTATIVA_FALHA_MS = 5_000;
// Folga pro 1o bloco (busca de noticia + geracao + TTS, ver noticias.py no backend) terminar
// de preparar ANTES do horario_inicio real do programa agendado -- coberta com folga em cima
// do timeout de 75s do proprio fetch (ver apiFetchComTimeout em prepararTexto).
const ANTECEDENCIA_PREPARO_SEGUNDOS = 90;
// Video que os players do YouTube tocam mudos por um instante so' pra "aquecer" o iframe (ver
// aquecerPlayer) -- o de exemplo da documentacao da IFrame API do YouTube, estavel ha' anos.
const VIDEO_AQUECIMENTO = "M7lc1UVf-VE";
// Assinatura sonora própria entre uma música e outra (gerada por backend/scripts/gerar_audio_proprio.py).
const ASSINATURA_PASSAGEM = "/audio/assinatura-passagem.mp3";
// Outro player segura a transmissão por até 60 s depois do último sinal: insiste um pouco além disso.
const ESPERA_OUTRO_PLAYER_MS = 10_000;
const TENTATIVAS_OUTRO_PLAYER = 7;
const MAX_PREPAROS_PERDIDOS = 2;

// Eventos de quem esta' usando um player persistente agora (faixa de fundo ou musica do bloco).
type EventosPlayer = {
  aoPronto: () => void;
  aoMudarEstado: (evento: any) => void;
  aoErro: (evento: any) => void;
};

// Iframe do YouTube que vive a pagina inteira (ver aquecerPlayer em useLiveEngine).
type PlayerPersistente = EventosPlayer & {
  id: string;
  player: { current: any };
  // onReady ja' disparou (loadVideoById/mute so' existem a partir dai')
  pronta: { current: boolean };
  // o iframe ja' chegou a tocar midia
  aquecido: { current: boolean };
  // ha' faixa da transmissao no player agora -- sem isso, o PLAYING e' o do aquecimento
  emUso: () => boolean;
};

type HistoricoFonte = { tipo: string; fala: string; musicas?: MusicaBloco[] };
type ContextoPreparo = {
  radialistaId: number;
  programaId: number;
  historicoBase: HistoricoFonte[];
  totalFalas: number;
  ultimaFala: string | null;
  // Início previsto (bruto, sem o desvio) do bloco a gerar com este contexto -- o relógio da hora
  // do backend decide pelo horário em que o bloco vai ao ar (ver lib/relogioAoVivo.ts).
  inicioBrutoMs: number;
};
type TextoPreparado = {
  segmento: Omit<ProgramSegment, "id">;
  audioBase64?: string | null;
  audioStatus?: LiveProgramResponse["audio_status"];
  audioErro?: string | null;
  // Preenchido so' quando o texto veio do preparo antecipado do backend (ver GET .../preparo e
  // app.live.prewarm) e o bloco e' dialogo multi-voz -- audio de cada linha ja sintetizado,
  // alinhado por indice com segmento.falas, pra' prepararAudio nao precisar buscar de novo.
  audiosFalasBase64?: (string | null)[] | null;
};

const DIAS_SEMANA_ORDEM = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function horarioParaSegundos(horario: string): number {
  const [h, m, s] = horario.split(":").map(Number);
  return h * 3600 + m * 60 + (s || 0);
}

// Duração do fade-out da cama musical que cobre o fim do programa até a hora cheia.
const FADE_FIM_PROGRAMA_S = 2;

function dentroDaJanela(segundosAgora: number, inicioSeg: number, fimSeg: number): boolean {
  // Janela semiaberta [inicio, fim): às 14:00:00 o programa das 12h–14h
  // já terminou. Isso deixa o watchdog cortar a cama no segundo exato, não um
  // segundo depois por considerar as duas pontas inclusivas.
  if (inicioSeg <= fimSeg) return segundosAgora >= inicioSeg && segundosAgora < fimSeg;
  return segundosAgora >= inicioSeg || segundosAgora < fimSeg;
}

function agoraNoFuso(timezone: string): { diaSemana: number; dataIso: string; segundosDoDia: number } {
  const partes = new Intl.DateTimeFormat("en-US", {
    timeZone: timezone,
    weekday: "short",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).formatToParts(new Date());
  const obter = (tipo: string) => partes.find((p) => p.type === tipo)?.value ?? "";
  const diaSemana = DIAS_SEMANA_ORDEM.indexOf(obter("weekday"));
  const dataIso = `${obter("year")}-${obter("month")}-${obter("day")}`;
  const hora = Number(obter("hour")) % 24;
  const minuto = Number(obter("minute"));
  const segundo = Number(obter("second"));
  return { diaSemana, dataIso, segundosDoDia: hora * 3600 + minuto * 60 + segundo };
}

// espelha app/guardrails/schedule.py (programa_no_ar / encontrar_programa_atual) do backend
export function programaNoAr(programa: Programa, timezone: string): boolean {
  if (!programa.ativo) return false;
  const { diaSemana, dataIso, segundosDoDia } = agoraNoFuso(timezone);
  if (programa.data_especifica) {
    if (programa.data_especifica !== dataIso) return false;
  } else if (programa.dias_semana.length > 0 && !programa.dias_semana.includes(diaSemana)) {
    return false;
  }
  return dentroDaJanela(segundosDoDia, horarioParaSegundos(programa.horario_inicio), horarioParaSegundos(programa.horario_fim));
}

// Segundos que faltam para o horario_fim com o programa no ar (null fora da janela). Serve ao fade de saída da
// cama musical, que deve terminar junto com a hora cheia em vez de cortar seco.
export function segundosParaFim(programa: Programa, timezone: string): number | null {
  if (!programaNoAr(programa, timezone)) return null;
  const { segundosDoDia } = agoraNoFuso(timezone);
  let falta = horarioParaSegundos(programa.horario_fim) - segundosDoDia;
  if (falta < 0) falta += 24 * 3600;
  return falta;
}

// Uma transmissão ligada à mão DENTRO da janela do programa também obedece ao horário_fim: em 30/11/2026 o painel
// foi aberto às 12:57 num programa das 12h às 14h e, por não ter sido "o agendamento" que ligou, o encerramento
// terminou às 13:59:22 sem cama musical e sem corte pontual. Fora da janela (teste, demo, plantão) segue manual.
export function iniciadoNaGrade(
  peloAgendamento: boolean,
  programa: Programa | null,
  timezone: string | null,
): boolean {
  if (peloAgendamento) return true;
  return Boolean(programa && timezone && programaNoAr(programa, timezone));
}

export function deveManterFundoAteFim(
  iniciadoPeloAgendamento: boolean,
  programa: Programa | null,
  timezone: string | null,
): boolean {
  return Boolean(iniciadoPeloAgendamento && programa && timezone && programaNoAr(programa, timezone));
}

// Quanto falta (em segundos) pro horario_inicio de hoje, ou null se o programa nao entra
// no ar hoje (inativo, dia da semana/data especifica nao bate) ou o horario ja passou --
// so' cobre o "hoje" do proprio fuso do programa de proposito (ver ANTECEDENCIA_PREPARO_SEGUNDOS
// abaixo): programa que comeca logo depois da meia-noite nao pre-aquece na virada do dia
// anterior, mesma limitacao que o disparo automatico (verificarHorarioAgendado) sempre teve.
export function segundosParaInicio(programa: Programa, timezone: string): number | null {
  if (!programa.ativo) return null;
  const { diaSemana, dataIso, segundosDoDia } = agoraNoFuso(timezone);
  if (programa.data_especifica) {
    if (programa.data_especifica !== dataIso) return null;
  } else if (programa.dias_semana.length > 0 && !programa.dias_semana.includes(diaSemana)) {
    return null;
  }
  const restante = horarioParaSegundos(programa.horario_inicio) - segundosDoDia;
  return restante > 0 ? restante : null;
}

function _semAcento(texto: string): string {
  return texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "");
}

// Fala de EMERGENCIA (TTS/LLM indisponivel), usada so' quando POST /live/.../proxima falha.
// O tipo segue o formato do programa (F6, lib/formatoPrograma.ts) com a mesma regra do motor
// (backend app/live/router.py::_tipo_proximo_bloco): estrutura personalizada em loop ou, vazia,
// abertura na largada e o roteiro do formato pelo deslocamento (n-1). O texto nao promete conteudo
// (F5/F6, D22): toda fala termina na reorientacao neutra, nome do programa e da radio.
export function gerarFalaLocal(
  radialista: Radialista,
  programa: Programa,
  totalFalas: number,
  nomeRadio?: string | null,
): Omit<ProgramSegment, "id" | "criado_em" | "origem"> {
  const reorientacao = falaReservaNeutra(programa.nome, nomeRadio);
  if (ehMusical(programa)) {
    return { tipo: "identificacao", fala: `${reorientacao} Obrigado pela companhia.` };
  }
  const nome = radialista.nome_locutor || "Locutor";
  // "encerramento" fica de fora do round-robin de propósito -- esse fallback local nao
  // sabe quanto tempo falta pro horario_fim (isso e' calculado no backend, ver perto_do_fim
  // em gerar_proxima_fala), entao deixar cair aqui por coincidencia do modulo faz o programa
  // encerrar cedo demais (tipo "encerramento" para o loop inteiro, ver gerarProximaFala abaixo).
  // Corte pontual no horario real continua garantido pelo watchdog verificarFimPontual.
  const roteiroCustom = programa.estrutura_blocos
    .map((b) => b.trim())
    .filter((b) => b && _semAcento(b.toLowerCase()) !== "encerramento");
  let tipo: string;
  if (roteiroCustom.length > 0) {
    tipo = roteiroCustom[totalFalas % roteiroCustom.length];
  } else if (totalFalas === 0) {
    tipo = "abertura";
  } else {
    const roteiroFormato = roteiroDoFormato(programa);
    tipo = roteiroFormato[(totalFalas - 1) % roteiroFormato.length];
  }
  // Este fallback não toca música nem traz assunto: as falas só reorientam, sem anunciar o que não vai ao ar.
  const falas: Record<string, string> = {
    abertura: `Muito bem, aqui é ${nome}. ${reorientacao} Obrigado pela companhia.`,
    chamada_ouvinte: `Manda seu recado pelo WhatsApp da rádio. ${reorientacao}`,
  };

  const falaGenerica = `${reorientacao} Obrigado pela companhia.`;
  return { tipo, fala: falas[tipo] ?? falaGenerica };
}

// Faixas planejadas do bloco que o player tentou e nunca conseguiu iniciar.
function anunciadasQueNaoTocaram(
  bloco: { video_id?: string | null; titulo_musica?: string | null; musicas?: MusicaBloco[] },
  tentativas: TentativaFaixa[],
): string[] {
  const planejadas = bloco.musicas?.length
    ? bloco.musicas
    : [{ video_id: bloco.video_id ?? "", titulo: bloco.titulo_musica ?? "" }];
  return planejadas
    .filter((m) => tentativas.some((t) => t.video_id === m.video_id)
      && !tentativas.some((t) => t.video_id === m.video_id && t.iniciou))
    .map((m) => m.titulo);
}

// Recusa do servidor (409) cujo motivo casa com o padrão.
function conflito(erro: unknown, motivo: RegExp): boolean {
  const falha = erro as { status?: number; message?: string } | null;
  return falha?.status === 409 && motivo.test(falha.message ?? "");
}

export function useLiveEngine() {
  const recuperacaoTextoRef = useRef(new RecuperacaoAoVivo());
  const recuperacaoVozRef = useRef(new RecuperacaoAoVivo());
  const reservaRef = useRef<{ programaId: number; expira: number; dados: Promise<{ disponivel: boolean; audio_base64?: string; texto?: string }> } | null>(null);
  const [radialistas, setRadialistas] = useState<Radialista[]>([]);
  const [radialistaId, setRadialistaId] = useState<number | null>(null);
  const [radioConta, setRadioConta] = useState<RadioConta | null>(null);
  const [programasTodos, setProgramasTodos] = useState<ProgramaOpcao[]>([]);
  const [carregandoProgramas, setCarregandoProgramas] = useState(true);
  const [programaId, setProgramaId] = useState<number | null>(null);
  const [programaAtivo, setProgramaAtivo] = useState(false);
  useEffect(() => {
    if (!programaAtivo) return;
    limparSinalDoPlayer();
    const liberar = protegerSessaoAoVivo();
    // Renova somente enquanto o servidor ainda reconhece a sessão. Cookie perdido exige login.
    // A renovação fica no aviso da página, junto à reconexão da sessão.
    let perdeu = sessaoAoVivoPendente();
    const atualizar = () => {
      if (sessaoAoVivoPendente()) perdeu = true;
      else if (perdeu) { perdeu = false; descartarPreparo(); }
    };
    window.addEventListener(EVENTO_SESSAO_AO_VIVO, atualizar);
    return () => { window.removeEventListener(EVENTO_SESSAO_AO_VIVO, atualizar); liberar(); };
  }, [programaAtivo]);
  const [gerandoFala, setGerandoFala] = useState(false);
  const [falasPrograma, setFalasPrograma] = useState<ProgramSegment[]>([]);
  const [erro, setErro] = useState("");
  // conta falhas de audio (embutido + fallback /tts, ou patrocinador/vinheta) em sequencia --
  // reseta a cada sucesso. `erro` acima e' um toast que a proxima fala sobrescreve, entao uma
  // falha isolada e uma queda prolongada da ElevenLabs pareciam identicas pro operador (o
  // programa ia silenciosamente virando "so musica" sem nenhum alerta que sobrevivesse mais
  // que um ciclo). Ver ALERTA_FALHA_AUDIO_CONSECUTIVAS abaixo pro limiar que vira alerta persistente.
  const [falhasAudioConsecutivas, setFalhasAudioConsecutivas] = useState(0);
  const [avisoGravacao, setAvisoGravacao] = useState("");
  const [abaEmSegundoPlano, setAbaEmSegundoPlano] = useState(false);
  // Navegador recusou som porque ninguem interagiu com a pagina ainda (ex.: /live aberto/
  // recarregado e programa iniciado pelo agendamento, sem clique): o play() da fala e' rejeitado
  // e o unMute() dos players do YouTube faz o video parar. Cada fonte bloqueada registra aqui como
  // se liberar (fala: tocar; musica/fundo: desmutar) e o primeiro clique/tecla na pagina (ou o
  // botao "Ativar som") roda tudo dentro do gesto do usuario, que o navegador aceita.
  const [audioBloqueado, setAudioBloqueado] = useState(false);
  const desbloqueiosAudioRef = useRef(new Map<"fala" | "musica" | "fundo", () => void>());
  // true quando o navegador deixa tocar som sem clique: autoplay liberado na configuracao
  // (flag --autoplay-policy=no-user-gesture-required, politica AutoplayAllowlist, permissao do
  // site) -- descoberto por sondarAutoplayComSom -- ou uma fala ja tocou com som nesta pagina.
  const somLiberadoRef = useRef(false);
  const [musicaAtual, setMusicaAtual] = useState<string | null>(null);
  // fim_segundos do corte calculado pelo backend (ver app/live/audio_analysis.py) pra faixa
  // atual -- quando null, a musica toca ate o fim real do video. Usado pro transport calcular
  // "restante" sem precisar esperar o proprio video carregar metadata.
  const [musicaFimSegundos, setMusicaFimSegundos] = useState<number | null>(null);
  const [estagioAtual, setEstagioAtual] = useState<EstagioAoVivo>("idle");
  // espelho de totalFalasRef so' pra re-renderizar quem depende dele (ex.: ProximosBlocosPanel)
  // -- a contagem real que o motor usa pra decidir a posicao no roteiro continua no ref abaixo.
  const [totalFalas, setTotalFalas] = useState(0);

  const ultimoIdRef = useRef<number | null>(null);
  const radialistaIdRef = useRef<number | null>(null);
  const programaIdRef = useRef<number | null>(null);
  const programaAtivoRef = useRef(false);
  const gerandoFalaRef = useRef(false);
  const falasProgramaRef = useRef<ProgramSegment[]>([]);
  // contagem real de falas geradas na transmissao -- falasProgramaRef fica limitado
  // a 20 itens (so pra exibir/mandar historico), entao nao serve pra achar a posicao
  // no roteiro depois que passa desse teto.
  const totalFalasRef = useRef(0);
  const programaTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const transicaoRef = useRef<AbortController | null>(null);
  const ultimoDisparoAutomaticoRef = useRef<string | null>(null);
  // chave (programaId-data) do programa agendado ja pre-aquecido (ver ANTECEDENCIA_PREPARO_SEGUNDOS
  // abaixo) -- evita rechamar preencher() a cada tick de 15s do watchdog pro mesmo programa.
  const preAquecidoAgendadoRef = useRef<string | null>(null);
  // true so' quando a transmissao atual foi disparada pelo watchdog de horario agendado
  // (verificarHorarioAgendado), nao pelo clique manual em "Comecar transmissao" -- usado pra
  // limitar o watchdog de corte pontual (verificarFimPontual) a esse caso. Sem essa distincao,
  // uma transmissao manual fora do horario configurado do programa (teste, demo, plantao fora
  // da grade normal) se autopausava sozinha ~1s depois de iniciada, porque o unico sinal que o
  // watchdog de corte olhava era "esta dentro do horario configurado agora", nao "foi a propria
  // grade que ligou isso".
  const iniciadoPeloAgendamentoRef = useRef(false);
  // true depois que o fade final da cama musical começou (um disparo por transmissão).
  const fadeFimIniciadoRef = useRef(false);
  const ytApiPromiseRef = useRef<Promise<void> | null>(null);
  const musicPlayerRef = useRef<any>(null);
  const musicApiProntaRef = useRef(false);
  const musicAquecidoRef = useRef(false);
  // eventos da faixa que tocarMusica esta' tocando agora -- null = player ocioso.
  const musicEventosRef = useRef<EventosPlayer | null>(null);
  const musicStopRef = useRef<(() => void) | null>(null);
  const audioFalaRef = useRef<HTMLAudioElement | null>(null);
  const bgPlayerRef = useRef<any>(null);
  // true quando ha' cama de fundo da transmissao no player (ver aplicarSessaoFundo) -- ducking e
  // fade cruzado so' mexem no volume nesse caso.
  const bgProntoRef = useRef(false);
  // onReady do player de fundo ja' disparou (loadVideoById/mute so' existem a partir dai').
  const bgApiProntaRef = useRef(false);
  // o iframe do fundo ja' chegou a tocar midia (ver aquecerPlayer).
  const bgAquecidoRef = useRef(false);
  // faixa de fundo da transmissao em andamento -- null = sem transmissao (player so' aquecido/parado).
  const bgSessaoRef = useRef<{ videoId: string; inicio: number; fim: number | null; titulo?: string } | null>(null);
  const bgIntervaloFimRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const bgFadeIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const musicFadeIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  // true depois que o player de fundo/musica desmuta pela 1a vez (ver onStateChange PLAYING
  // em iniciarMusicaFundo/tocarMusica) -- sem essa guarda, cada PLAYING subsequente (ex.: apos
  // o seekTo de loop) chamaria unMute()/fade de novo, sobrescrevendo o volume que o ducking
  // ja tiver ajustado nesse meio tempo.
  const bgDesmutadoRef = useRef(false);
  const musicDesmutadoRef = useRef(false);
  // A fila pertence à transmissão, não à execução de um player. Trocar de bloco
  // não invalida a escrita/síntese que ainda está em andamento para os seguintes.
  const filaPreparoRef = useRef<FilaPreparo<ContextoPreparo, TextoPreparado, SegmentoPreparado> | null>(null);
  const gravacaoBlobsRef = useRef<Blob[]>([]);
  const falhasBlocoRef = useRef<string[]>([]);
  const tentativasBlocoRef = useRef<TentativaFaixa[]>([]);
  // cama de arquivo próprio; com ela no ar, o player de fundo do YouTube fica ocioso
  const camaArquivoRef = useRef<CamaArquivo | null>(null);
  const silenciosBlocoRef = useRef<Silencio[]>([]);
  // quando o último som em primeiro plano acaba; null enquanto algum está no ar
  const fimSomRef = useRef<{ em: number; musica: boolean } | null>(null);
  // final de um fade-out que ainda toca por baixo do bloco seguinte
  const caudaMusicaRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const assinaturaRef = useRef<HTMLAudioElement | null>(null);
  // avisos de bloco ao servidor saem em ordem, sem segurar o áudio
  const filaEventosRef = useRef<Promise<unknown>>(Promise.resolve());
  const preparosPerdidosRef = useRef(0);
  // Captura do áudio da aba (música + fala + vinhetas como foram ao ar). null = sem captura:
  // o export cai no fallback de só falas/vinhetas TTS (gravacaoBlobsRef).
  const gravacaoAbaRef = useRef<GravacaoAba | null>(null);
  // incrementado a cada chamada de gerarProximaFala -- pularFala usa isso pra
  // "aposentar" a execucao em andamento (a que estava tocando quando o usuario
  // clicou em "Proxima fala") depois que ela acorda do pararFala/musicStopRef,
  // pra ela nao concorrer com a nova execucao nem re-agendar o timer do loop.
  const execucaoAtualRef = useRef(0);
  // Quanto o último bloco que começou a tocar ficou atrás da cadeia bruta de horário previsto.
  const desvioPrevistoRef = useRef(0);

  useEffect(() => {
    if (typeof window === "undefined") return;

    if (window.YT && window.YT.Player) {
      ytApiPromiseRef.current = Promise.resolve();
      return;
    }

    ytApiPromiseRef.current = new Promise((resolve) => {
      const anterior = window.onYouTubeIframeAPIReady;
      window.onYouTubeIframeAPIReady = () => {
        anterior?.();
        resolve();
      };
    });

    if (!document.getElementById("youtube-iframe-api")) {
      const script = document.createElement("script");
      script.id = "youtube-iframe-api";
      script.src = "https://www.youtube.com/iframe_api";
      document.body.appendChild(script);
    }
  }, []);

  // Aquece os players do YouTube assim que a pagina estiver visivel (ver aquecerPlayer) -- tem
  // que acontecer antes do inicio agendado, que pode pegar a pagina em segundo plano.
  useEffect(() => {
    if (typeof document === "undefined") return;
    let montado = true;
    const aquecer = () => {
      aquecerPlayer(playerFundo);
      aquecerPlayer(playerMusica);
    };
    ytApiPromiseRef.current?.then(() => {
      if (montado) aquecer();
    });
    const aoFicarVisivel = () => {
      if (!document.hidden) aquecer();
    };
    document.addEventListener("visibilitychange", aoFicarVisivel);
    return () => {
      montado = false;
      document.removeEventListener("visibilitychange", aoFicarVisivel);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // o "ao vivo" e' um loop client-side (setTimeout recursivo em gerarProximaFala) --
  // sem processo no servidor sustentando ele. Aba em segundo plano ou minimizada leva
  // o navegador a throttlar/pausar esse timer (principalmente mobile), e o locutor
  // simplesmente para de falar sem erro nenhum pra investigar. Avisa na hora.
  useEffect(() => {
    if (typeof document === "undefined") return;

    function verificarVisibilidade() {
      setAbaEmSegundoPlano(document.hidden && programaAtivoRef.current);
    }

    document.addEventListener("visibilitychange", verificarVisibilidade);
    return () => document.removeEventListener("visibilitychange", verificarVisibilidade);
  }, []);

  // Qualquer clique/tecla na pagina ja' conta como interacao pro navegador -- libera o som
  // pendente na hora, sem obrigar o operador a achar o botao "Ativar som". click/keydown (e nao
  // pointerdown) porque sao eventos que ativam a pagina tambem no toque.
  const liberarAudioAtualRef = useRef<() => void>(() => {});
  liberarAudioAtualRef.current = liberarAudio;
  useEffect(() => {
    void sondarAutoplayComSom();
    const aoInteragir = () => {
      if (desbloqueiosAudioRef.current.size > 0) liberarAudioAtualRef.current();
    };
    document.addEventListener("click", aoInteragir, true);
    document.addEventListener("keydown", aoInteragir, true);
    return () => {
      document.removeEventListener("click", aoInteragir, true);
      document.removeEventListener("keydown", aoInteragir, true);
    };
  }, []);

  async function carregarRadialistasEProgramas() {
    try {
      const lista = await apiFetch<Radialista[]>("/config/radialistas");
      setRadialistas(lista);
      try {
        const listasDeProgramas = await Promise.all(
          lista.map((r) =>
            apiFetch<Programa[]>(`/config/radialistas/${r.id}/programas`).catch(() => [] as Programa[])
          )
        );
        const combinado: ProgramaOpcao[] = lista.flatMap((r, i) =>
          listasDeProgramas[i].map((p) => ({
            ...p,
            radialistaId: r.id,
            radialistaNome: r.nome_locutor || `Radialista #${r.id}`,
          }))
        );
        setProgramasTodos(combinado);
      } finally {
        setCarregandoProgramas(false);
      }
    } catch (err) {
      setErro(err instanceof ApiError ? err.message : "Erro ao carregar radialistas");
      setCarregandoProgramas(false);
    }
  }

  useEffect(() => {
    carregarRadialistasEProgramas();
    apiFetch<RadioConta>("/config/radio")
      .then(setRadioConta)
      .catch(() => setRadioConta(null));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // selecionar um programa carrega junto todos os dados vinculados a ele
  // (radialista dono, repertorio, assuntos, voz etc.)
  function selecionarPrograma(opcao: ProgramaOpcao, iniciarAutomaticamente = false) {
    const radialista = radialistas.find((r) => r.id === opcao.radialistaId);
    if (!radialista) return;

    // Mesmo programa/radialista ja em pre-aquecimento (ver ANTECEDENCIA_PREPARO_SEGUNDOS no
    // watchdog de agendamento abaixo): NAO reseta nem descarta a fila, senao o 1o bloco que
    // ja estava sendo preparado (busca de noticia + geracao + TTS, pode levar dezenas de
    // segundos) e jogado fora bem na hora que o programa entraria no ar com ele pronto.
    const jaPreAquecendoEsteMesmo =
      programaIdRef.current === opcao.id && radialistaIdRef.current === radialista.id && filaPreparoRef.current !== null;

    if (!jaPreAquecendoEsteMesmo) {
      pausarPrograma();
      falasProgramaRef.current = [];
      setFalasPrograma([]);
      totalFalasRef.current = 0;
      setTotalFalas(0);
      ultimoIdRef.current = null;

      radialistaIdRef.current = radialista.id;
      setRadialistaId(radialista.id);
      setRadialistaAtualId(radialista.id);

      programaIdRef.current = opcao.id;
      setProgramaId(opcao.id);
    }

    // Comeca a preparar o 1o bloco (texto + audio) desde ja, mesmo antes de "Comecar
    // transmissao": quando o operador clicar (ou o horario agendado disparar), o locutor
    // ja sobe no ar sabendo o que falar em vez de ficar mudo enquanto o bloco e' gerado.
    obterFilaPreparo().preencher();

    if (iniciarAutomaticamente) iniciarPrograma(true);
  }

  function limparTimerPrograma() {
    transicaoRef.current?.abort();
    transicaoRef.current = null;
    if (programaTimerRef.current) {
      clearTimeout(programaTimerRef.current);
      programaTimerRef.current = null;
    }
  }

  function pararFala() {
    if (audioFalaRef.current) {
      const audio = audioFalaRef.current;
      audioFalaRef.current = null;
      audio.pause();
      removerDesbloqueioAudio("fala");
      // pause() nao dispara "ended" -- resolve na mao a promise que
      // reproduzirAudioPreparado esta esperando, senao ela fica pendurada.
      audio.onended?.(new Event("ended"));
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
  }

  // toca um audio ja sintetizado (preparado com antecedencia por prepararSegmento);
  // sem audio pronto, preserva a cama musical e pula a fala: uma voz generica do navegador
  // quebra mais a credibilidade da radio que uma contingencia curta e identificada no painel.
  // Devolve quanto tempo (segundos, medido no relogio de parede) o audio ficou
  // realmente no ar -- e' a duracao REAL da fala, nao uma estimativa (ver
  // atualizarDuracaoFala, que soma isso por bloco).
  // Frente K.6 (alternativa): cada bloco de fala e' uma chamada de sintese isolada (ElevenLabs
  // nao suporta request stitching no eleven_v3 -- previous_text/previous_request_ids da erro
  // nesse modelo, ver texto_anterior em app.tts.client), entao a PROSODIA de um clipe pro outro
  // nao tem como continuar de verdade via API. Isso aqui NAO resolve isso -- so' declica a borda
  // de cada clipe (fade curto de entrada/saida) pra sumir com o "clique"/corte digital abrupto
  // no início e no fim de cada mp3 isolado, que e' um problema separado (defeito de edicao, nao
  // de entonacao) e esse sim da pra corrigir do lado do audio.
  const FADE_BORDA_FALA_MS = 80;
  // Rede de seguranca pro play() da fala: sem isso, um bloqueio silencioso do navegador que
  // nunca dispara "playing" nem "error" nem "ended" trava a transmissao inteira nesse bloco pra
  // sempre (nada mais desbloqueia a Promise em reproduzirAudioPreparado). Bem acima de qualquer
  // fala real (ver ORCAMENTOS em app.live.formato, maior meta e' ~65s de abertura).
  const TIMEOUT_SEGURANCA_FALA_MS = 3 * 60 * 1000;

  // Sem navigator.userActivation (navegador antigo) assume que pode -- mantem o comportamento
  // de antes em vez de segurar o som pra sempre.
  function paginaTemInteracao(): boolean {
    if (somLiberadoRef.current) return true;
    if (typeof navigator === "undefined") return true;
    const ativacao = (navigator as Navigator & { userActivation?: { hasBeenActive: boolean } }).userActivation;
    return ativacao?.hasBeenActive ?? true;
  }

  async function sondarAutoplayComSom(): Promise<boolean> {
    if (!somLiberadoRef.current && (await sondarAutoplay())) somLiberadoRef.current = true;
    return somLiberadoRef.current;
  }

  function registrarDesbloqueioAudio(fonte: "fala" | "musica" | "fundo", liberar: () => void) {
    desbloqueiosAudioRef.current.set(fonte, liberar);
    setAudioBloqueado(true);
  }

  function removerDesbloqueioAudio(fonte: "fala" | "musica" | "fundo") {
    if (!desbloqueiosAudioRef.current.delete(fonte)) return;
    if (desbloqueiosAudioRef.current.size === 0) setAudioBloqueado(false);
  }

  // Ordem importa: fundo antes da musica (o fade cruzado da musica ajusta o volume do fundo).
  function liberarAudio() {
    const pendentes = desbloqueiosAudioRef.current;
    const ordem = (["fundo", "musica", "fala"] as const).filter((fonte) => pendentes.has(fonte));
    const acoes = ordem.map((fonte) => pendentes.get(fonte)!);
    pendentes.clear();
    setAudioBloqueado(false);
    acoes.forEach((liberar) => liberar());
  }

  function fadeVolumeAudioElemento(audio: HTMLAudioElement, duracaoMs: number, alvo: number) {
    const inicio = audio.volume;
    const delta = alvo - inicio;
    // Aba em segundo plano (operador olhando outra aba/janela minimizada) nao roda
    // requestAnimationFrame: o fade de entrada nunca saia do volume 0 e a fala inteira tocava
    // muda -- texto no historico, voz nenhuma, sem erro. Oculta = pula direto pro alvo.
    if (Math.abs(delta) < 0.01 || duracaoMs <= 0 || document.hidden) {
      audio.volume = alvo;
      return;
    }
    const inicioMs = performance.now();
    let concluido = false;
    const passo = () => {
      if (concluido) return;
      const progresso = Math.min(1, (performance.now() - inicioMs) / duracaoMs);
      audio.volume = Math.max(0, Math.min(1, inicio + delta * progresso));
      if (progresso >= 1) {
        concluido = true;
      } else if (audioFalaRef.current === audio) {
        requestAnimationFrame(passo);
      }
    };
    requestAnimationFrame(passo);
    // Trava: se a aba sair de foco no meio do fade, o rAF congela -- o timer garante o alvo.
    setTimeout(() => {
      if (concluido || audioFalaRef.current !== audio) return;
      concluido = true;
      audio.volume = alvo;
    }, duracaoMs + 50);
  }

  async function reproduzirAudioPreparado(audioUrl: string | null, _texto: string, aoConcluir?: () => void, gerenciarFundo = true): Promise<number> {
    const inicio = Date.now();
    if (!audioUrl) {
      setEstagioAtual("idle");
      return 0;
    }
    if (gerenciarFundo) duckMusicaFundo(true);
    setEstagioAtual("fala");
    try {
      if (audioUrl) {
        // Rede de seguranca: se por qualquer motivo o audio da chamada anterior nao foi
        // pausado (ver comentario abaixo sobre onerror/timeout), garante aqui que ele nao
        // continua tocando por baixo do novo -- sem isso a fala nova soa "por cima" da anterior.
        if (audioFalaRef.current) {
          try { audioFalaRef.current.pause(); } catch { /* ignora falha ao pausar audio anterior */ }
          audioFalaRef.current = null;
        }
        const audio = new Audio(audioUrl);
        // Sem interacao na pagina: comeca mudo -- volume=0 sozinho nao basta pra passar pela
        // politica de autoplay do navegador (ela olha o atributo `muted`, nao o volume) -- mesmo
        // truque ja usado nos players do YouTube (mute:1 ate PLAYING) pra sobreviver ao inicio
        // agendado sem gesto do usuario. Com interacao, comeca com som: com a aba em segundo
        // plano o Chrome trata midia muda (muted ou volume 0) como "video-only" e aborta o play()
        // pra economizar energia ("video-only background media was paused to save power") -- a
        // fala era pulada inteira com o texto no historico. Oculta = volume cheio direto (o fade
        // de entrada nao roda sem requestAnimationFrame mesmo).
        const somPermitido = paginaTemInteracao();
        audio.muted = !somPermitido;
        audio.volume = somPermitido && document.hidden ? 1 : 0;
        audioFalaRef.current = audio;
        let fadeSaidaTimeout: ReturnType<typeof setTimeout> | null = null;
        const limparFadeSaida = () => {
          if (fadeSaidaTimeout) {
            clearTimeout(fadeSaidaTimeout);
            fadeSaidaTimeout = null;
          }
        };
        audio.addEventListener(
          "loadedmetadata",
          () => {
            if (!Number.isFinite(audio.duration) || audio.duration <= 0) return;
            const atrasoMs = Math.max(0, audio.duration * 1000 - FADE_BORDA_FALA_MS);
            fadeSaidaTimeout = setTimeout(() => fadeVolumeAudioElemento(audio, FADE_BORDA_FALA_MS, 0), atrasoMs);
          },
          { once: true }
        );
        // audio.play() pode rejeitar (autoplay bloqueado pelo navegador, sobretudo em inicio
        // agendado sem gesto do usuario) ou onerror pode disparar depois -- sem sinalizar isso,
        // o texto da fala ja fica gravado no historico (adicionarFala roda antes/independente
        // disso) e some em silencio, dando a impressao de "texto tocou, voz nao".
        let falhouReproducao = false;
        // Qual das saidas de falha disparou -- vai na mensagem de erro pra dar pra' diagnosticar
        // sem abrir o console (autoplay bloqueado, midia invalida e travamento pedem correcoes
        // diferentes).
        let motivoFalha = "";
        let desmutado = false;
        const desmutarQuandoComecarDeVerdade = () => {
          if (desmutado) return;
          desmutado = true;
          registrarEntradaSom("voz");
          audio.muted = false;
          fadeVolumeAudioElemento(audio, FADE_BORDA_FALA_MS, 1);
        };
        // onended (fim natural) ja' significa que o audio parou sozinho -- mas onerror/timeout
        // NAO garantem isso: o elemento pode continuar tocando de verdade por baixo enquanto o
        // programa ja' segue pro proximo bloco, soando como uma fala "por cima" da outra. Toda
        // saida que nao seja onended precisa pausar explicitamente antes de liberar a Promise.
        const pararEFinalizar = (finalizar: () => void) => {
          try { audio.pause(); } catch { /* ignora falha ao pausar */ }
          finalizar();
        };
        await new Promise<void>((resolve) => {
          const armarTimeoutSeguranca = () => setTimeout(() => {
            falhouReproducao = true;
            motivoFalha = `nenhum evento de fim em ${TIMEOUT_SEGURANCA_FALA_MS / 1000}s (paused=${audio.paused}, muted=${audio.muted}, tempo=${Number(audio.currentTime ?? 0).toFixed(1)}s)`;
            limparFadeSaida();
            pararEFinalizar(resolve);
          }, TIMEOUT_SEGURANCA_FALA_MS);
          let timeoutSeguranca: ReturnType<typeof setTimeout> | null = armarTimeoutSeguranca();
          const finalizar = () => {
            removerDesbloqueioAudio("fala");
            if (timeoutSeguranca) {
              clearTimeout(timeoutSeguranca);
              timeoutSeguranca = null;
            }
            resolve();
          };
          audio.onended = () => {
            if (audio.ended) aoConcluir?.();
            limparFadeSaida();
            finalizar();
          };
          audio.onerror = () => {
            falhouReproducao = true;
            motivoFalha = `erro de midia codigo ${audio.error?.code ?? "?"}${audio.error?.message ? ` (${audio.error.message})` : ""}`;
            limparFadeSaida();
            pararEFinalizar(finalizar);
          };
          // desmuta so' quando o evento "playing" confirma que ja esta' tocando de verdade --
          // a Promise de play() resolvida so' significa que o PEDIDO foi aceito, nao que o
          // audio ja esta' renderizando frame nenhum. Desmutar nesse momento (como a versao
          // anterior fazia) faz o Chrome cancelar o autoplay de volta pra pausado quando nao
          // houve gesto do usuario -- mesma armadilha ja documentada em tocarMusica pros
          // players do YouTube (so' desmuta no PlayerState.PLAYING, nunca antes).
          audio.addEventListener("playing", desmutarQuandoComecarDeVerdade, { once: true });
          const falharPlay = (err: unknown) => {
            falhouReproducao = true;
            motivoFalha = `play() rejeitado: ${err instanceof Error ? `${err.name}: ${err.message}` : String(err)}`;
            limparFadeSaida();
            pararEFinalizar(finalizar);
          };
          audio.play().catch((err: unknown) => {
            const nome = err instanceof Error ? err.name : "";
            // AbortError com a aba oculta = economia de energia do Chrome sobre midia muda (ver
            // somPermitido acima; pode escapar se a aba foi pro fundo entre criar e tocar). Se a
            // pagina ja pode tocar som, tenta de novo com som; senao, desmutar depois nao
            // passaria no autoplay -- segura a fala igual NotAllowedError.
            const abortadaEmSegundoPlano = nome === "AbortError" && document.hidden;
            if (abortadaEmSegundoPlano && audioFalaRef.current === audio && paginaTemInteracao()) {
              audio.muted = false;
              audio.volume = 1;
              audio.play().catch(falharPlay);
              return;
            }
            if (!(nome === "NotAllowedError" || abortadaEmSegundoPlano) || audioFalaRef.current !== audio) {
              falharPlay(err);
              return;
            }
            // Autoplay bloqueado por falta de interacao com a pagina: segura a fala (sem timeout
            // de seguranca, que pularia ela em 3 min) ate' o operador clicar em "Ativar som". O
            // play() de liberarAudio roda dentro do clique, entao o navegador aceita -- e dali em
            // diante a pagina ja tem interacao e as proximas falas tocam sozinhas.
            if (timeoutSeguranca) {
              clearTimeout(timeoutSeguranca);
              timeoutSeguranca = null;
            }
            registrarDesbloqueioAudio("fala", () => {
              if (audioFalaRef.current !== audio) return;
              timeoutSeguranca = armarTimeoutSeguranca();
              // dentro do clique ja pode tocar com som -- mudo, a aba oculta abortaria de novo
              audio.muted = false;
              audio.play().catch(falharPlay);
            });
          });
        });
        if (falhouReproducao) {
          falhasBlocoRef.current.push("audio_falhou");
          console.error("Falha ao reproduzir o audio da fala:", motivoFalha, { oculta: document.hidden });
          setErro(`Falha ao reproduzir o audio da fala; texto ficou sem voz. Motivo: ${motivoFalha}${document.hidden ? " [aba em segundo plano]" : ""}`);
          setFalhasAudioConsecutivas((n) => n + 1);
        }
        URL.revokeObjectURL(audioUrl);
        if (audioFalaRef.current === audio) {
          audioFalaRef.current = null;
        }
        // por cima de uma música não há fim de som: ela segue no ar
        if (desmutado && !musicStopRef.current) fimSomRef.current = { em: Date.now(), musica: false };
        return (Date.now() - inicio) / 1000;
      }
      return 0;
    } finally {
      if (gerenciarFundo) duckMusicaFundo(false);
      setEstagioAtual("idle");
    }
  }

  const VOLUME_FUNDO_NORMAL = 18;
  const VOLUME_FUNDO_BAIXO = 6;
  const FADE_DUCK_MS = 900;
  const FADE_DUCK_ENTRADA_MS = 150;
  const FADE_MUSICA_MS = 1500;
  // quanto esperar o player chegar em PLAYING antes de insistir/desistir (ver tocarMusica)
  const MUSICA_VIGIA_INICIO_MS = 12000;
  // teto de trocas por faixa que nao toca -- evita loop se o YouTube estiver fora do ar
  const MAX_MUSICAS_SUBSTITUTAS = 2;
  const FADE_MUSICA_SAIDA_S = FADE_MUSICA_MS / 1000;

  // Rampa o volume de um player do YouTube ate' `alvo` em vez do salto instantaneo de setVolume --
  // sem isso toda transicao (fala->fundo, fundo->musica, musica->fim) soa cortada, tipo audio colado
  // em vez de uma mixagem de estudio de verdade (reclamacao do usuario sobre abertura/fechamento de
  // bloco de musica soando estranho). `intervalRef` guarda o timer em andamento pra essa rampa
  // especifica ser cancelada se uma nova comecar antes de terminar (troca de bloco rapida, por ex.).
  function fadeVolumeYoutube(
    player: any,
    intervalRef: { current: ReturnType<typeof setInterval> | null },
    alvo: number,
    duracaoMs: number,
    passos = 12,
    inicioForcado?: number
  ) {
    if (!player) return;
    if (intervalRef.current) {
      clearInterval(intervalRef.current);
      intervalRef.current = null;
    }
    let inicio = alvo;
    // getVolume() logo depois de um setVolume() nosso (ex.: reset pra 0 antes do fade-in) devolve
    // valor requente (medido: volta 100 mesmo com setVolume(0) acabado de chamar -- o setVolume e'
    // assincrono/postMessage pro iframe, getVolume nao reflete na hora) -- quando o chamador ja sabe
    // o volume de partida (porque acabou de defini-lo), inicioForcado evita essa leitura ruim, que
    // antes zerava o delta e colapsava o fade inteiro num salto instantaneo.
    if (typeof inicioForcado === "number") {
      inicio = inicioForcado;
    } else {
      try {
        if (typeof player.getVolume === "function") inicio = player.getVolume();
      } catch {
        // player pode nao estar pronto ainda -- fica com inicio = alvo (sem rampa, so' aplica direto)
      }
    }
    const delta = alvo - inicio;
    if (Math.abs(delta) < 1) {
      try {
        player.setVolume(alvo);
      } catch {
        // ignora falha ao ajustar volume
      }
      return;
    }
    let passo = 0;
    intervalRef.current = setInterval(() => {
      passo += 1;
      try {
        player.setVolume(Math.max(0, Math.min(100, Math.round(inicio + delta * (passo / passos)))));
      } catch {
        // player pode ja ter sido destruido no meio da rampa
      }
      if (passo >= passos && intervalRef.current) {
        clearInterval(intervalRef.current);
        intervalRef.current = null;
      }
    }, duracaoMs / passos);
  }

  // YT.Player.destroy() remove o iframe do DOM e nao devolve a div original com o id --
  // sem recriar a div antes do proximo `new YT.Player(id, ...)`, o construtor nao acha alvo
  // nenhum e falha em silencio (sem onReady/onError), travando ate o timeout de seguranca.
  // Acontece sempre que dois videos tocam em sequencia no mesmo player (bloco com chamada +
  // audio intermediario + musica, por ex.), porque o segundo tocarMusica reusa o mesmo id.
  function garantirContainerYoutube(id: string) {
    if (typeof document === "undefined") return;
    if (document.getElementById(id)) return;
    const raiz = document.getElementById("yt-players-root");
    if (!raiz) return;
    const div = document.createElement("div");
    div.id = id;
    raiz.appendChild(div);
  }

  function registrarEntradaSom(antes: Silencio["antes"]) {
    const anterior = fimSomRef.current;
    fimSomRef.current = null;
    if (anterior && silenciosBlocoRef.current.length < 8) {
      silenciosBlocoRef.current.push({ antes, ms: Math.min(86_400_000, Math.max(0, Math.round(Date.now() - anterior.em))) });
    }
  }

  function pararCaudaMusica() {
    if (!caudaMusicaRef.current) return;
    clearTimeout(caudaMusicaRef.current);
    caudaMusicaRef.current = null;
    if (musicFadeIntervalRef.current) {
      clearInterval(musicFadeIntervalRef.current);
      musicFadeIntervalRef.current = null;
    }
    try {
      musicPlayerRef.current?.stopVideo?.();
      musicPlayerRef.current?.mute?.();
    } catch {
      // ignora falha ao parar o player
    }
  }

  function tocarAssinatura() {
    if (!paginaTemInteracao()) return;
    const audio = new Audio(ASSINATURA_PASSAGEM);
    audio.volume = 0.8;
    assinaturaRef.current = audio;
    audio.play().catch(() => {});
  }

  function pararPassagem() {
    pararCaudaMusica();
    try { assinaturaRef.current?.pause(); } catch { /* ignora falha ao pausar */ }
    assinaturaRef.current = null;
    fimSomRef.current = null;
  }

  function playerCama() {
    return camaArquivoRef.current ?? bgPlayerRef.current;
  }

  function duckMusicaFundo(baixo: boolean) {
    if (!bgProntoRef.current || !playerCama()) return;
    fadeVolumeYoutube(playerCama(), bgFadeIntervalRef, baixo ? VOLUME_FUNDO_BAIXO : VOLUME_FUNDO_NORMAL, baixo ? FADE_DUCK_ENTRADA_MS : FADE_DUCK_MS);
  }

  // O Chrome nao carrega midia de um frame que nunca tocou nada enquanto a pagina esta' oculta
  // (aba em segundo plano, janela minimizada) -- so' quando ela volta a aparecer. Fundo e musica
  // do bloco criavam um iframe novo do YouTube a cada inicio/faixa, entao no inicio agendado com
  // o painel em segundo plano a cama ficava presa carregando (medido no Chrome: BUFFERING em t=0
  // ate' a aba voltar pra frente) e cada musica do bloco ficava muda ate' o timeout, enquanto a
  // voz tocava normal (o <audio> e' do frame principal, que ja' tocou midia). Por isso cada iframe
  // nasce uma vez so', com a pagina visivel, toca um instante mudo e pausa; dali em diante
  // loadVideoById carrega a faixa mesmo com a pagina oculta.
  function aquecerPlayer(alvo: PlayerPersistente) {
    if (typeof document === "undefined" || document.hidden || !window.YT?.Player) return;
    if (!alvo.player.current) {
      garantirContainerYoutube(alvo.id);
      // fora da pagina do ao vivo nao ha' onde montar o iframe
      if (document.getElementById(alvo.id)) criarPlayerPersistente(alvo);
      return;
    }
    // criado, mas a pagina sumiu antes de chegar a tocar -- tenta de novo agora que esta' visivel
    if (alvo.pronta.current && !alvo.aquecido.current && !alvo.emUso()) alvo.player.current.playVideo();
  }

  // Sem player aquecido ainda (a pagina nao ficou visivel desde que abriu), quem vai usar cria
  // aqui mesmo -- oculta, o Chrome so' carrega quando ela aparecer; o onReady chama aoPronto.
  function criarPlayerPersistente(alvo: PlayerPersistente) {
    garantirContainerYoutube(alvo.id);
    alvo.pronta.current = false;
    alvo.player.current = new window.YT.Player(alvo.id, {
      height: "0",
      width: "0",
      videoId: VIDEO_AQUECIMENTO,
      // mudo e' sempre permitido, com ou sem gesto do usuario -- o aquecimento so' precisa tocar
      playerVars: { autoplay: 0, controls: 0, mute: 1 },
      events: {
        onReady: (evento: any) => {
          alvo.pronta.current = true;
          if (alvo.emUso()) alvo.aoPronto();
          else if (!document.hidden) evento.target.playVideo();
        },
        onStateChange: (evento: any) => {
          if (evento.data === window.YT.PlayerState.PLAYING) alvo.aquecido.current = true;
          if (alvo.emUso()) alvo.aoMudarEstado(evento);
          // aquecimento (ou player ocioso): basta ter comecado a tocar
          else if (evento.data === window.YT.PlayerState.PLAYING) evento.target.pauseVideo();
        },
        onError: (evento: any) => {
          if (alvo.emUso()) alvo.aoErro(evento);
          else console.error("Erro ao aquecer o player do YouTube:", alvo.id, evento?.data);
        },
      },
    });
  }

  function destruirPlayer(alvo: PlayerPersistente) {
    if (alvo.player.current) {
      try {
        alvo.player.current.destroy();
      } catch {
        // ignora falha ao destruir o player
      }
      alvo.player.current = null;
    }
    alvo.pronta.current = false;
    alvo.aquecido.current = false;
  }

  const playerFundo: PlayerPersistente = {
    id: "yt-bg-player",
    player: bgPlayerRef,
    pronta: bgApiProntaRef,
    aquecido: bgAquecidoRef,
    emUso: () => bgSessaoRef.current !== null && !camaArquivoRef.current,
    aoPronto: () => aplicarSessaoFundo(),
    aoMudarEstado: (evento) => aoMudarEstadoFundo(evento),
    aoErro: (evento) => console.error("Erro no player da musica de fundo:", bgSessaoRef.current?.videoId, evento?.data),
  };

  const playerMusica: PlayerPersistente = {
    id: "yt-live-player",
    player: musicPlayerRef,
    pronta: musicApiProntaRef,
    aquecido: musicAquecidoRef,
    emUso: () => musicEventosRef.current !== null,
    aoPronto: () => musicEventosRef.current?.aoPronto(),
    aoMudarEstado: (evento) => musicEventosRef.current?.aoMudarEstado(evento),
    aoErro: (evento) => musicEventosRef.current?.aoErro(evento),
  };

  // Para a cama da transmissao mas mantem o iframe (ja' aquecido) pro proximo inicio -- recriar
  // aqui voltaria ao problema do frame novo com a pagina oculta (ver aquecerPlayer).
  function pararMusicaFundo() {
    bgProntoRef.current = false;
    bgSessaoRef.current = null;
    removerDesbloqueioAudio("fundo");
    if (bgIntervaloFimRef.current) {
      clearInterval(bgIntervaloFimRef.current);
      bgIntervaloFimRef.current = null;
    }
    if (bgFadeIntervalRef.current) {
      clearInterval(bgFadeIntervalRef.current);
      bgFadeIntervalRef.current = null;
    }
    camaArquivoRef.current?.stopVideo();
    camaArquivoRef.current = null;
    if (bgPlayerRef.current && bgApiProntaRef.current) {
      try {
        bgPlayerRef.current.stopVideo();
        bgPlayerRef.current.mute();
      } catch {
        // ignora falha ao parar musica de fundo
      }
    }
  }

  // musica do bloco no ar = fundo fica em 0 (fade cruzado); fala no ar = abaixado.
  function volumeAlvoFundo() {
    return musicStopRef.current ? 0 : audioFalaRef.current ? VOLUME_FUNDO_BAIXO : VOLUME_FUNDO_NORMAL;
  }

  function aoMudarEstadoFundo(evento: any) {
    const player = evento.target;
    const sessao = bgSessaoRef.current;
    if (!sessao) return;
    // loop: volta pro ponto de inicio da faixa em vez de parar no fim
    if (evento.data === window.YT.PlayerState.ENDED) {
      player.seekTo(sessao.inicio, true);
      player.playVideo();
    }
    // so' desmuta quando a reproducao muda de verdade pra PLAYING (nao logo apos
    // playVideo(), que so' inicia o buffer) -- chamar unMute() cedo demais, antes do
    // autoplay mudo ter realmente "pegado", faz o Chrome tratar como troca pra audio
    // com som sem gesto do usuario e cancela a reproducao de volta pra UNSTARTED (-1),
    // travando o player mudo pra sempre (bug relatado: ducking "nao sobe/desce na
    // pratica" -- na real nem tinha audio nenhum rodando pra ouvir a mudanca).
    if (evento.data === window.YT.PlayerState.PLAYING && !bgDesmutadoRef.current) {
      bgDesmutadoRef.current = true;
      const desmutar = () => {
        if (bgPlayerRef.current !== player || !bgSessaoRef.current) return;
        player.unMute();
        player.setVolume(volumeAlvoFundo());
      };
      // sem interacao na pagina, unMute() faz o Chrome parar o video -- segue mudo ate' o clique
      if (paginaTemInteracao()) desmutar();
      else registrarDesbloqueioAudio("fundo", desmutar);
    }
  }

  // Poe a faixa de bgSessaoRef no player de fundo (criado/aquecido antes, ver aquecerPlayer).
  function aplicarSessaoFundo() {
    const player = bgPlayerRef.current;
    const sessao = bgSessaoRef.current;
    if (!player || !bgApiProntaRef.current || !sessao || camaArquivoRef.current) return;
    if (bgIntervaloFimRef.current) {
      clearInterval(bgIntervaloFimRef.current);
      bgIntervaloFimRef.current = null;
    }
    bgDesmutadoRef.current = false;
    // Som ja' liberado: carrega com som -- midia muda com a pagina oculta o Chrome pausa pra
    // economizar energia (mesmo problema da fala, ver reproduzirAudioPreparado). Sem som
    // liberado, mudo e' o unico jeito do autoplay passar; desmuta no clique (ver onStateChange).
    if (paginaTemInteracao()) {
      player.unMute();
      player.setVolume(volumeAlvoFundo());
    } else {
      player.mute();
    }
    player.loadVideoById({ videoId: sessao.videoId, startSeconds: sessao.inicio });
    bgProntoRef.current = true;
    // fundo toca em loop -- o corte antes de silencio/fala no final precisa voltar pro inicio
    // na marca, nao esperar o fim.
    if (sessao.fim != null) {
      const { inicio, fim } = sessao;
      bgIntervaloFimRef.current = setInterval(() => {
        const atual = bgPlayerRef.current?.getCurrentTime?.();
        if (typeof atual === "number" && atual >= fim) bgPlayerRef.current?.seekTo(inicio, true);
      }, 500);
    }
  }

  function iniciarCamaArquivo(url: string, titulo: string) {
    if (!programaAtivoRef.current) return;
    camaArquivoRef.current?.stopVideo();
    const cama = criarCamaArquivo(url);
    camaArquivoRef.current = cama;
    bgSessaoRef.current = { videoId: "", inicio: 0, fim: null, titulo };
    bgProntoRef.current = true;
    const tocar = () => {
      if (camaArquivoRef.current !== cama) return;
      cama.setVolume(volumeAlvoFundo());
      cama.playVideo().catch((err) => console.error("Falha ao tocar a cama musical:", err));
    };
    if (paginaTemInteracao()) tocar();
    else registrarDesbloqueioAudio("fundo", tocar);
  }

  async function iniciarMusicaFundo() {
    if (!radialistaIdRef.current || !programaIdRef.current || !ytApiPromiseRef.current) return;

    let videoId: string;
    let inicioSegundos = 0;
    let fimSegundos: number | null = null;
    let titulo = "";
    try {
      const musica = await apiFetch<{
        video_id: string;
        titulo: string;
        inicio_segundos?: number;
        fim_segundos?: number | null;
        arquivo?: string | null;
      }>(`/live/${radialistaIdRef.current}/programas/${programaIdRef.current}/musica-fundo`);
      if (musica.arquivo) {
        iniciarCamaArquivo(musica.arquivo, (musica.titulo ?? "").slice(0, 200));
        return;
      }
      videoId = musica.video_id;
      inicioSegundos = musica.inicio_segundos ?? 0;
      fimSegundos = musica.fim_segundos ?? null;
      titulo = (musica.titulo ?? "").slice(0, 200);
    } catch {
      return; // sem musica de fundo disponivel (sem chave do YouTube, etc.) -- segue so com as falas
    }

    try {
      await ytApiPromiseRef.current;
    } catch {
      return;
    }
    if (!window.YT || !window.YT.Player || !programaAtivoRef.current) return;

    bgSessaoRef.current = { videoId, inicio: inicioSegundos, fim: fimSegundos, titulo };
    // player ainda carregando: o onReady aplica a sessao
    if (!bgPlayerRef.current) criarPlayerPersistente(playerFundo);
    else aplicarSessaoFundo();
  }

  // Toca uma faixa e devolve quanto tempo (segundos, relogio de parede) ela ficou
  // realmente no ar -- duracao REAL, igual reproduzirAudioPreparado, pra somar por
  // bloco (ver atualizarDuracaoFala). `falha` vem preenchida quando o player nao conseguiu
  // tocar a faixa (erro do YouTube ou nunca comecou) -- o caller troca por uma substituta
  // (ver tocarMusicaComSubstituta) em vez de pular o bloco mudo.
  function tocarMusica(
    videoId: string,
    titulo: string,
    inicioSegundos = 0,
    fimSegundos: number | null = null,
    aoConcluir?: () => void,
    duracaoSegundos?: number | null,
    // chamado quando a musica fica AUDIVEL (depois do unMute, nunca com a pagina sem interacao) --
    // e' o gatilho da fala sobre a introducao (ver falarSobreIntroducao).
    aoFicarAudivel?: () => void,
    // como a faixa acaba e se o que vem depois dela começa por voz (consultado na hora da passagem)
    passagem?: { tipoFinal?: TipoFinal | null; vozEmSeguida: () => boolean },
  ): Promise<{ segundos: number; falha?: string; iniciou?: boolean; concluiu?: boolean }> {
    const TIMEOUT_SEGURANCA_MS = limiteMusicaMs(duracaoSegundos, inicioSegundos, fimSegundos);
    const inicio = Date.now();

    return new Promise((resolvePromise) => {
      async function iniciar() {
        if (typeof window === "undefined" || !ytApiPromiseRef.current) {
          console.error("Player do YouTube indisponivel, musica nao tocou:", videoId, titulo);
          resolvePromise({ segundos: 0, falha: "player_indisponivel" });
          return;
        }

        try {
          await ytApiPromiseRef.current;
        } catch {
          console.error("API do YouTube nao carregou, musica nao tocou:", videoId, titulo);
          resolvePromise({ segundos: 0, falha: "api_indisponivel" });
          return;
        }

        if (!window.YT || !window.YT.Player) {
          console.error("API do YouTube nao carregou, musica nao tocou:", videoId, titulo);
          resolvePromise({ segundos: 0 });
          return;
        }

        setMusicaAtual(titulo || "Musica ao vivo");
        setMusicaFimSegundos(fimSegundos);
        setEstagioAtual("musica");

        let finalizado = false;
        let comecou = false;
        let timeoutId: ReturnType<typeof setTimeout>;
        let vigiaInicioId: ReturnType<typeof setTimeout> | undefined;
        let intervaloFimId: ReturnType<typeof setInterval> | undefined;
        let vigiaProgressoId: ReturnType<typeof setInterval> | undefined;
        const finalizar = (concluiu = false, falha?: string, caudaMs = 0) => {
          if (finalizado) return;
          if (concluiu && musicDesmutadoRef.current) aoConcluir?.();
          finalizado = true;
          clearTimeout(timeoutId);
          if (vigiaInicioId) clearTimeout(vigiaInicioId);
          if (intervaloFimId) clearInterval(intervaloFimId);
          if (vigiaProgressoId) clearInterval(vigiaProgressoId);
          musicStopRef.current = null;
          if (musicEventosRef.current === eventos) musicEventosRef.current = null;
          removerDesbloqueioAudio("musica");
          // para mas nao destroi: o iframe aquecido e' o que deixa a proxima faixa tocar com a
          // pagina oculta (ver aquecerPlayer). Num fade-out com voz em seguida, o final segue por baixo dela.
          if (caudaMs > 0) {
            caudaMusicaRef.current = setTimeout(pararCaudaMusica, caudaMs);
          } else {
            try {
              musicPlayerRef.current?.stopVideo?.();
              musicPlayerRef.current?.mute?.();
            } catch {
              // ignora falha ao parar o player
            }
          }
          if (comecou) fimSomRef.current = { em: Date.now() + caudaMs, musica: true };
          // rampa de volta ao normal mesmo quando chega aqui sem passar pelo fade antecipado do
          // poll abaixo (ENDED natural, erro, timeout de seguranca) -- melhor uma rampa curta que
          // um salto instantaneo de volume nesses casos tambem.
          if (bgProntoRef.current) {
            fadeVolumeYoutube(playerCama(), bgFadeIntervalRef, caudaMs > 0 ? VOLUME_FUNDO_BAIXO : VOLUME_FUNDO_NORMAL, FADE_DUCK_MS);
          }
          setMusicaAtual(null);
          setMusicaFimSegundos(null);
          setEstagioAtual("idle");
          resolvePromise({ segundos: (Date.now() - inicio) / 1000, falha, iniciou: comecou, concluiu });
        };
        timeoutId = setTimeout(() => finalizar(false, "tempo_excedido"), TIMEOUT_SEGURANCA_MS);
        musicStopRef.current = () => finalizar();

        // vigia de inicio: player que nunca chega em PLAYING (video preso carregando, bloqueio
        // sem onError) antes deixava o bloco mudo ate' o timeout de 6min. Insiste no playVideo
        // uma vez e, se mesmo assim nao comecar, desiste pra o caller tocar uma substituta. Com a
        // aba em segundo plano e o player ainda nao aquecido, o navegador so' carrega quando ela
        // aparecer (ver aquecerPlayer) -- ai' so' reagenda.
        const vigiarInicio = (tentativa: number) => {
          vigiaInicioId = setTimeout(() => {
            if (finalizado || comecou) return;
            if (typeof document !== "undefined" && document.hidden && !musicAquecidoRef.current) return vigiarInicio(tentativa);
            if (tentativa === 0) {
              try {
                musicPlayerRef.current?.playVideo?.();
              } catch {
                // ignora -- a proxima checagem decide
              }
              return vigiarInicio(1);
            }
            console.error("Musica nao comecou a tocar no player do YouTube:", videoId, titulo);
            finalizar(false, "nao_iniciou");
          }, MUSICA_VIGIA_INICIO_MS);
        };
        vigiarInicio(0);

        const carregar = () => {
          const player = musicPlayerRef.current;
          if (finalizado || !player) return;
          // a cauda da anterior acaba aqui, sem que o timer dela pare esta
          if (caudaMusicaRef.current) {
            clearTimeout(caudaMusicaRef.current);
            caudaMusicaRef.current = null;
          }
          if (fimSomRef.current?.musica) tocarAssinatura();
          // fade de saida da faixa anterior ainda rodando nao pode brigar com o volume desta
          if (musicFadeIntervalRef.current) {
            clearInterval(musicFadeIntervalRef.current);
            musicFadeIntervalRef.current = null;
          }
          musicDesmutadoRef.current = false;
          // Som ja' liberado: carrega com som (volume minimo, o fade cruzado sobe no PLAYING) --
          // midia muda com a pagina oculta o Chrome pausa pra economizar energia (mesmo problema
          // da fala, ver reproduzirAudioPreparado). Sem som liberado, mudo e' o unico jeito do
          // autoplay passar; desmuta no clique (ver aoMudarEstado).
          if (paginaTemInteracao()) {
            player.unMute();
            player.setVolume(1);
          } else {
            player.mute();
          }
          player.loadVideoById({ videoId, startSeconds: inicioSegundos });

          // corta antes de silencio longo/fala no final da faixa (analisado no backend, ver
          // app/live/audio_analysis.py) -- sem isso tocaria ate o fim real do video, que pode
          // ter trecho falado ou vazio. Como sair depende de como a faixa acaba (ver lib/passagem.ts).
          if (fimSegundos != null) {
            let plano: PlanoSaida | null = null;
            let fadeIniciado = false;
            intervaloFimId = setInterval(() => {
              // antes de esta faixa comecar, a posicao do player ainda e' a da anterior
              if (!comecou) return;
              const atual = musicPlayerRef.current?.getCurrentTime?.();
              if (typeof atual !== "number") return;
              if (!plano) {
                // num fade-out, só no ponto de passagem se sabe o que vem depois
                const fade = passagem?.tipoFinal === "fade";
                if (fade && atual < fimSegundos) return;
                plano = planejarSaida(fimSegundos, passagem?.tipoFinal, fade && passagem!.vozEmSeguida());
                fadeIniciado = plano.fadeAPartirS <= inicioSegundos;
              }
              if (!fadeIniciado && atual >= plano.fadeAPartirS) {
                fadeIniciado = true;
                fadeVolumeYoutube(musicPlayerRef.current, musicFadeIntervalRef, 0, plano.fadeMs);
                if (bgProntoRef.current) fadeVolumeYoutube(playerCama(), bgFadeIntervalRef, VOLUME_FUNDO_NORMAL, plano.fadeMs);
              }
              if (atual >= plano.seguirEmS) finalizar(true, undefined, plano.deixarCauda ? plano.fadeMs : 0);
            }, PASSAGEM.INTERVALO_POSICAO_MS);
          }
        };

        const eventos: EventosPlayer = {
          aoPronto: carregar,
          aoMudarEstado: (evento: any) => {
            if (evento.data === window.YT.PlayerState.PLAYING && !comecou) {
              comecou = true;
              clearTimeout(timeoutId);
              const duracaoReal = evento.target?.getDuration?.();
              timeoutId = setTimeout(() => finalizar(false, "tempo_excedido"),
                limiteMusicaMs(duracaoReal || duracaoSegundos, inicioSegundos, fimSegundos));
              let ultimoTempo = evento.target?.getCurrentTime?.();
              let ultimoAvanco = Date.now();
              vigiaProgressoId = setInterval(() => {
                const tempo = evento.target?.getCurrentTime?.();
                if (typeof tempo !== "number") return;
                if (tempo !== ultimoTempo) { ultimoTempo = tempo; ultimoAvanco = Date.now(); }
                else if (musicDesmutadoRef.current && Date.now() - ultimoAvanco >= 20000) finalizar(false, "reproducao_travou");
              }, 2000);
            }
            if (evento.data === window.YT.PlayerState.ENDED) {
              // o player e' o mesmo para todas as faixas: um fim que chega antes de esta comecar e' da anterior
              if (comecou) finalizar(true);
              else console.warn("Retorno atrasado da faixa anterior ignorado:", videoId, titulo);
            }
            // so' desmuta/inicia o fade cruzado quando a musica realmente comecar a tocar --
            // ver o mesmo cuidado no player de fundo (aoMudarEstadoFundo) sobre por que
            // desmutar cedo demais cancela o autoplay de volta pra UNSTARTED.
            if (evento.data === window.YT.PlayerState.PLAYING && !musicDesmutadoRef.current && !finalizado) {
              const player = evento.target;
              const desmutar = () => {
                if (finalizado || musicPlayerRef.current !== player) return;
                musicDesmutadoRef.current = true;
                registrarEntradaSom("musica");
                player.unMute();
                // fade cruzado: musica sobe de silencio enquanto o fundo desce pro lugar dela, em
                // vez do salto instantaneo de antes (fundo mudo + musica em volume cheio na mesma
                // batida) -- e' o que soava "colado"/artificial na abertura do bloco.
                player.setVolume(0);
                fadeVolumeYoutube(player, musicFadeIntervalRef, 100, FADE_MUSICA_MS, 12, 0);
                if (bgProntoRef.current) fadeVolumeYoutube(playerCama(), bgFadeIntervalRef, 0, FADE_MUSICA_MS);
                aoFicarAudivel?.();
              };
              // sem interacao na pagina, unMute() faz o Chrome parar o video -- a faixa segue
              // muda (o tempo do bloco continua correndo) ate' o clique em "Ativar som".
              if (paginaTemInteracao()) desmutar();
              else if (!desbloqueiosAudioRef.current.has("musica")) registrarDesbloqueioAudio("musica", desmutar);
            }
          },
          // codigos do player: 2 parametro invalido, 5 erro de HTML5, 100 video removido/privado,
          // 101/150 dono do video bloqueou embed -- sem log aqui a musica so' "nao tocava", sem
          // pista nenhuma de qual desses era (ver post-mortem que motivou isso)
          aoErro: (evento: any) => {
            console.error("Erro ao tocar musica no player do YouTube:", videoId, titulo, evento?.data);
            // erro depois de ja' ter comecado a tocar: o ouvinte ja' ouviu a musica -- pedir
            // substituta aqui tocava outra versao da MESMA musica logo em seguida. So' segue.
            finalizar(false, `erro_${evento?.data ?? "desconhecido"}`);
          },
        };
        musicEventosRef.current = eventos;

        // player ainda carregando: o onReady chama carregar
        if (!musicPlayerRef.current) criarPlayerPersistente(playerMusica);
        else if (musicApiProntaRef.current) carregar();
      }

      iniciar();
    });
  }

  // Fala do locutor por cima da introducao instrumental da 1a musica do bloco (o "ramp" de radio, ver
  // lib/falaSobreIntro.ts): a musica entra, a voz entra 2 s depois com a musica abaixada e termina antes do
  // vocal -- em vez de a fala tocar inteira ANTES da musica. So' existe quando o backend conhece o inicio do
  // vocal e a fala cabe na introducao; qualquer outro caso segue o fluxo de sempre (fala e depois musica).
  type FalaSobreIntro = {
    plano: PlanoFalaSobreIntro;
    // true assim que a fala foi disparada (por cima da musica ou, no plano B, antes da substituta)
    iniciada: boolean;
    // fala em andamento por cima da musica -- o bloco espera por ela antes de seguir
    emAndamento: Promise<void> | null;
    aoFicarAudivel: () => void;
    // plano B: a musica falhou antes de ficar audivel (video removido/embed bloqueado) -- a fala nao se perde,
    // toca inteira antes da substituta como no fluxo normal
    falarAntes: () => Promise<number>;
  };

  function criarFalaSobreIntro(
    plano: PlanoFalaSobreIntro, audioUrl: string, texto: string, aoConcluirFala: () => void,
  ): FalaSobreIntro {
    const posicaoMusica = () => {
      const t = musicPlayerRef.current?.getCurrentTime?.();
      return typeof t === "number" ? t : -1;
    };
    const musicaNoAr = () => musicStopRef.current != null;

    async function falarSobreIntroducao() {
      // espera a musica chegar na posicao de entrada (buffering atrasa); se parar/falhar antes, desiste
      const limite = Date.now() + FALA_SOBRE_INTRO.ESPERA_MAX_ENTRADA_MS;
      while (musicaNoAr() && posicaoMusica() < plano.posicaoEntradaS) {
        if (Date.now() > limite) break;
        await new Promise((resolver) => setTimeout(resolver, 100));
      }
      if (!musicaNoAr() || posicaoMusica() < plano.posicaoEntradaS) {
        console.warn("Fala sobre a introducao descartada: a musica nao chegou na posicao de entrada", plano);
        URL.revokeObjectURL(audioUrl);
        return;
      }
      fadeVolumeYoutube(
        musicPlayerRef.current, musicFadeIntervalRef,
        FALA_SOBRE_INTRO.VOLUME_MUSICA_SOB_FALA, FALA_SOBRE_INTRO.FADE_ABAIXAR_MS,
      );
      // nunca fala por cima do vocal: se a fala ainda esta no ar na posicao de corte (ou a musica acabou/foi
      // pulada), para -- pararFala resolve a promise de reproduzirAudioPreparado.
      const vigia = setInterval(() => {
        if (!musicaNoAr() || posicaoMusica() >= plano.posicaoCorteS) pararFala();
      }, 150);
      try {
        await reproduzirAudioPreparado(audioUrl, texto, aoConcluirFala, false);
      } finally {
        clearInterval(vigia);
      }
      if (musicaNoAr()) {
        fadeVolumeYoutube(musicPlayerRef.current, musicFadeIntervalRef, 100, FALA_SOBRE_INTRO.FADE_VOLTAR_MS);
        setEstagioAtual("musica");
      }
    }

    const rampa: FalaSobreIntro = {
      plano,
      iniciada: false,
      emAndamento: null,
      aoFicarAudivel: () => {
        if (rampa.iniciada) return;
        rampa.iniciada = true;
        rampa.emAndamento = falarSobreIntroducao().catch((err) => {
          console.error("Falha na fala sobre a introducao da musica:", err);
        });
      },
      falarAntes: async () => {
        rampa.iniciada = true;
        return reproduzirAudioPreparado(audioUrl, texto, aoConcluirFala);
      },
    };
    return rampa;
  }

  // Toca a faixa e, se o player nao conseguir (video removido/embed bloqueado/nunca comecou),
  // pede uma substituta ao backend (outra versao da mesma musica, ou outra faixa do programa) e
  // toca ela -- musica chamada pelo locutor precisa tocar, nao pode sumir do bloco em silencio.
  async function tocarMusicaComSubstituta(
    faixa: MusicaBloco,
    ativa: () => boolean,
    aoConcluir?: (faixa: MusicaBloco) => void,
    falaSobreIntro?: FalaSobreIntro | null,
    vozEmSeguida: () => boolean = () => false,
  ): Promise<number> {
    let segundos = 0;
    let atual = faixa;
    for (let tentativa = 0; ; tentativa++) {
      const resultado = await tocarMusica(
        atual.video_id, atual.titulo, atual.inicio_segundos ?? 0, atual.fim_segundos ?? null,
        () => aoConcluir?.(atual), atual.duracao_segundos,
        // so' a faixa original tem o inicio do vocal medido; a substituta toca sem fala por cima
        tentativa === 0 ? falaSobreIntro?.aoFicarAudivel : undefined,
        { tipoFinal: atual.tipo_final, vozEmSeguida },
      );
      segundos += resultado.segundos;
      tentativasBlocoRef.current.push({
        video_id: atual.video_id, titulo: atual.titulo,
        resultado: resultado.falha ? "falhou" : resultado.concluiu ? "concluida" : "interrompida",
        iniciou: resultado.iniciou === true, motivo: resultado.falha ?? null,
        segundos: Math.round(resultado.segundos * 1000) / 1000, substituta: tentativa > 0,
        fim_planejado_s: atual.fim_segundos ?? null, tipo_final: atual.tipo_final ?? null,
      });
      if (resultado.falha) falhasBlocoRef.current.push(resultado.falha);
      if (falaSobreIntro && !falaSobreIntro.iniciada && resultado.falha && ativa()) {
        await falaSobreIntro.falarAntes();
      }
      if (!resultado.falha || tentativa >= MAX_MUSICAS_SUBSTITUTAS || !ativa()) return segundos;
      try {
        atual = await apiFetch<MusicaBloco>(`/live/${radialistaIdRef.current}/programas/${programaIdRef.current}/musica-substituta`, {
          method: "POST",
          body: JSON.stringify({ video_id: atual.video_id, titulo: atual.titulo, motivo: resultado.falha,
            iniciou: resultado.iniciou === true }),
        });
        // Os próximos textos podem ter sido preparados comentando a faixa que falhou.
        descartarPreparo();
      } catch (err) {
        console.error("Sem musica substituta pra faixa que nao tocou:", atual.video_id, err);
        // os textos prontos contavam com esta faixa
        descartarPreparo();
        return segundos;
      }
      if (!ativa()) return segundos;
    }
  }

  // Sufixo com titulo+canal de cada musica do bloco, pro historico mandado ao backend --
  // o locutor so anuncia a 1a faixa quando emenda [BLOCO_MUSICAS:N] (ver gerarProximaFala),
  // entao sem isso a IA nunca sabe o que emendou depois dela pra poder comentar assim que
  // a sequencia acabar (ver instrucao correspondente em app.live.router).
  function linhaMusicasHistorico(fala: { musicas?: MusicaBloco[]; nao_tocaram?: string[] }): string {
    const perdidas = fala.nao_tocaram?.length ? ` [Anunciada e não tocou: ${fala.nao_tocaram.join(", ")}]` : "";
    if (!fala.musicas || fala.musicas.length === 0) return perdidas;
    const lista = fala.musicas.map((m) => (m.canal ? `${m.titulo} - ${m.canal}` : m.titulo)).join(", ");
    return ` [Música(s) tocada(s) nesse bloco: ${lista}]${perdidas}`;
  }

  function adicionarFala(segmento: Omit<ProgramSegment, "id">) {
    const novaFala: ProgramSegment = { ...segmento, id: Date.now() };
    const atualizadas = [novaFala, ...falasProgramaRef.current].slice(0, 20);
    falasProgramaRef.current = atualizadas;
    setFalasPrograma(atualizadas);
    // vinheta desativada pulada no backend consome mais de uma posicao do roteiro (passos_roteiro)
    totalFalasRef.current += segmento.passos_roteiro ?? 1;
    setTotalFalas(totalFalasRef.current);
    return novaFala;
  }

  // Grava a duracao REAL de um bloco ja tocado (soma do tempo de ar de cada musica +
  // cada fala que o compoe, medida em gerarProximaFala/inserirNaTransmissao) no item de
  // historico correspondente -- so' preenchido depois que o bloco termina de tocar,
  // porque antes disso a duracao real ainda nao existe.
  function atualizarDuracaoFala(id: number, duracaoSegundos: number) {
    const atualizadas = falasProgramaRef.current.map((f) =>
      f.id === id ? { ...f, duracao_segundos: Math.round(duracaoSegundos) } : f
    );
    falasProgramaRef.current = atualizadas;
    setFalasPrograma(atualizadas);
  }

  // Entrega o texto antes do TTS para liberar a escrita do próximo bloco.
  async function prepararTexto(contexto: ContextoPreparo, ativa: () => boolean): Promise<TextoPreparado> {
    const texto = await prepararTextoSemHorario(contexto, ativa);
    return { ...texto, segmento: { ...texto.segmento, inicio_bruto_ms: contexto.inicioBrutoMs } };
  }

  async function prepararTextoSemHorario(contexto: ContextoPreparo, ativa: () => boolean): Promise<TextoPreparado> {
    // Preserva o preparo existente; não consome IA nem enche a fila com reservas durante o login.
    while (sessaoAoVivoPendente() && ativa()) await new Promise((resolver) => setTimeout(resolver, 500));
    if (!ativa()) throw new Error("Preparo cancelado");
    await recuperacaoTextoRef.current.aguardar(ativa);
    if (!ativa()) throw new Error("Preparo cancelado");
    const { historicoBase, totalFalas: totalFalasAtual, ultimaFala: ultimaFalaAtual } = contexto;
    let segmento: Omit<ProgramSegment, "id">;
    // audio ja sintetizado dentro de /proxima (ver Plano B.3) -- so' preenchido quando o backend
    // conseguiu; guardado fora de `segmento` pra nao carregar mp3 em base64 dentro do historico
    // de falas (falasProgramaRef guarda os ultimos 20 blocos).
    let audioBase64: string | null | undefined;
    let audioStatus: LiveProgramResponse["audio_status"];
    let audioErro: string | null | undefined;
    let audiosFalasBase64: (string | null)[] | null | undefined;

    // Primeiro bloco da sessao (historico vazio): tenta usar o preparo antecipado que o backend
    // ja' fez em segundo plano uns segundos antes do horario_inicio (ver GET .../preparo e
    // app.live.prewarm) -- poupa a espera de LLM+TTS bem na hora que o programa deve comecar,
    // que e' justamente o que atrasa um inicio agendado sem essa antecedencia. Preparo
    // indisponivel (ninguem preparou a tempo) ou qualquer erro de rede cai no /proxima normal
    // logo abaixo, sem diferenca de comportamento.
    if (totalFalasAtual === 0) {
      try {
        const preparo = await apiFetch<
          { disponivel: boolean; audios_falas_base64?: (string | null)[] } & Partial<LiveProgramResponse>
        >(`/live/${contexto.radialistaId}/programas/${contexto.programaId}/preparo`);
        if (preparo.disponivel) {
          const { disponivel: _disponivel, audio_base64, audio_status, audio_erro, audios_falas_base64, ...resposta } = preparo;
          if (ativa()) setErro("");
          return {
            segmento: { ...(resposta as LiveProgramResponse), origem: "ia" },
            audioBase64: audio_base64,
            audioStatus: audio_status,
            audioErro: audio_erro,
            audiosFalasBase64: audios_falas_base64 ?? null,
          };
        }
      } catch {
        // preparo indisponivel/erro de rede -- nao e' uma falha real, so' segue pro fluxo normal.
      }
    }

    const inicioPrevistoMs = inicioAEnviar(contexto.inicioBrutoMs, desvioPrevistoRef.current, Date.now());
    try {
      const { audio_base64, audio_status, audio_erro, audios_falas_base64, ...resposta } =
        await apiFetchComTimeout<LiveProgramResponse>(
          `/live/${contexto.radialistaId}/programas/${contexto.programaId}/proxima`,
          {
            method: "POST",
            body: JSON.stringify({
              incluir_audio: false,
              player_id: identidadePlayer(),
              historico: historicoBase
                .slice(0, 8)
                .reverse()
                .map((fala) => `${fala.tipo}: ${fala.fala}${linhaMusicasHistorico(fala)}`),
              total_falas: totalFalasAtual,
              perfil_pos_producao: "radio_fm",
              ultima_fala: ultimaFalaAtual,
              inicio_previsto: new Date(inicioPrevistoMs).toISOString(),
            }),
          },
          // Inclui apuração jornalística antes da locução; o áudio segue preparado em paralelo.
          75_000
        );
      audioBase64 = audio_base64;
      audioStatus = audio_status;
      audioErro = audio_erro;
      audiosFalasBase64 = audios_falas_base64 ?? null;
      segmento = { ...resposta, origem: "ia", inicio_previsto_ms: inicioPrevistoMs };
      recuperacaoTextoRef.current.sucesso();
      if (ativa()) setErro("");
    } catch (err) {
      const semCredito = err instanceof ApiError && /cr[ée]ditos|indispon[ií]vel/i.test(err.message);
      if (err instanceof ApiError && err.status === 409 && /outro player/i.test(err.message)) throw err;
      recuperacaoTextoRef.current.falhou(semCredito ? ESPERA_IA_SEM_CREDITO_MS : 0);
      const radialistaAtual = radialistas.find((r) => r.id === contexto.radialistaId);
      const programaAtual = programasTodos.find((p) => p.id === contexto.programaId);
      if (radialistaAtual && programaAtual) {
        const local = gerarFalaLocal(radialistaAtual, programaAtual, totalFalasAtual, radioConta?.nome_radio);
        segmento = { ...local, criado_em: new Date().toISOString(), origem: "local" };
        if (ativa()) setErro(err instanceof ApiError ? `${err.message}. Usando fala local.` : "IA indisponivel. Usando fala local.");
      } else {
        // F5 (D16): reorientação neutra, sem prometer conteúdo que não está agendado.
        segmento = {
          tipo: "comentario",
          fala: falaReservaNeutra(programaAtual?.nome, radioConta?.nome_radio),
          criado_em: new Date().toISOString(),
          origem: "local",
        };
        if (ativa()) setErro(err instanceof ApiError ? err.message : "IA indisponivel");
      }
    }
    return { segmento, audioBase64, audioStatus, audioErro, audiosFalasBase64 };
  }

  // Só fica pronto após baixar a voz ou vinheta e concluir o tratamento Rádio FM.
  async function prepararAudio(texto: TextoPreparado, contexto: ContextoPreparo, ativa: () => boolean): Promise<SegmentoPreparado> {
    const { segmento, audioBase64, audioStatus, audioErro, audiosFalasBase64 } = texto;
    const ultimaFalaAtual = contexto.ultimaFala;

    // Falha de texto: identificação pronta do próprio programa cobre a pausa.
    // Nunca apresentar notícia antiga, anunciar música ou confirmar pedido por ela.
    if (segmento.origem === "local") {
      try {
        if (reservaRef.current?.programaId !== contexto.programaId || reservaRef.current.expira <= Date.now()) {
          reservaRef.current = { programaId: contexto.programaId, expira: Date.now() + 60_000, dados: apiFetchComTimeout(
            `/live/${contexto.radialistaId}/programas/${contexto.programaId}/reserva`, {}, 5_000) };
        }
        const reserva = await reservaRef.current.dados;
        if (reserva.disponivel && reserva.audio_base64) {
          const bytes = Uint8Array.from(atob(reserva.audio_base64), (c) => c.charCodeAt(0));
          const blob = new Blob([bytes], { type: "audio/mpeg" });
          return { segmento: { ...segmento, tipo: "vinheta", fala: reserva.texto ?? "" },
            audioUrl: URL.createObjectURL(blob), audioBlob: blob, audiosFalas: null };
        }
      } catch {
        // Storage também pode estar indisponível. A cama musical permanece tocando.
      }
    }

    const arquivoPronto = segmento.vinheta_id || segmento.patrocinador_audio || audioBase64 || audiosFalasBase64;
    if (!arquivoPronto && !recuperacaoVozRef.current.disponivel()) {
      return { segmento, audioUrl: null, audioBlob: null, audiosFalas: null };
    }

    // dialogo multi-voz (mais de um radialista no programa): busca um audio por linha,
    // cada uma com a voz do radialista que falou -- em vez de um audio unico pro bloco.
    if (segmento.falas && segmento.falas.length > 0) {
      // previous_text pra ElevenLabs (ver texto_anterior em LiveTtsRequest): dentro de um dialogo
      // multi-voz, cada linha continua a linha anterior do mesmo bloco; a primeira linha continua
      // a ultima fala do bloco anterior (falasProgramaRef, mais recente primeiro).
      const audiosFalas = await Promise.all(
        segmento.falas.map(async (linha, indice): Promise<AudioFala> => {
          const textoAnterior = indice > 0 ? segmento.falas![indice - 1].texto : ultimaFalaAtual;
          // ja veio pronto do preparo antecipado (ver prepararTexto) -- poupa o /tts por linha.
          const prontoAntecipado = audiosFalasBase64?.[indice];
          if (prontoAntecipado) {
            const bytes = Uint8Array.from(atob(prontoAntecipado), (c) => c.charCodeAt(0));
            const blob = new Blob([bytes], { type: "audio/mpeg" });
            return { url: URL.createObjectURL(blob), blob };
          }
          if (audiosFalasBase64 && indice < audiosFalasBase64.length && prontoAntecipado === null) {
            // null dentro da lista significa síntese já tentada e sem resultado;
            // lista ausente significa que o backend deixou a geração para o painel.
            if (ativa()) setErro("Uma voz do diálogo não foi concluída. Linha pulada para evitar repetir uma geração já solicitada.");
            return { url: null, blob: null };
          }
          try {
            const blob = await apiFetchBlobComTimeout(`/live/${contexto.radialistaId}/tts`, {
              method: "POST",
              body: JSON.stringify({
                perfil_pos_producao: "radio_fm",
                texto: linha.texto,
                tipo: segmento.tipo,
                voz_id: linha.voz_id,
                texto_anterior: textoAnterior,
                programa_id: contexto.programaId,
              }),
            }, 60_000);
            recuperacaoVozRef.current.sucesso();
            return { url: URL.createObjectURL(blob), blob };
          } catch (err) {
            recuperacaoVozRef.current.falhou();
            console.error("Falha ao gerar audio TTS (dialogo multi-voz), mantendo cama musical", err);
            if (ativa()) setErro(err instanceof ApiError ? `${err.message}. Linha pulada; cama musical mantida.` : "Voz IA indisponivel. Linha pulada; cama musical mantida.");
            return { url: null, blob: null };
          }
        })
      );
      return { segmento, audioUrl: null, audioBlob: null, audiosFalas };
    }

    // Sequências musicais sem locução não devem chamar TTS com texto vazio.
    if (!segmento.fala.trim() && !segmento.vinheta_id && !segmento.patrocinador_audio) {
      return { segmento, audioUrl: null, audioBlob: null, audiosFalas: null };
    }

    let audioUrl: string | null = null;
    let audioBlob: Blob | null = null;
    try {
      // audio ja veio pronto no proprio /proxima (ver Plano B.3) -- poupa o round-trip
      // separado de /tts. So' vem preenchido quando o backend conseguiu sintetizar;
      // qualquer outro caso cai nos ramos de sempre (patrocinador/vinheta/POST /tts).
      if (audioBase64) {
        const bytes = Uint8Array.from(atob(audioBase64), (c) => c.charCodeAt(0));
        audioBlob = new Blob([bytes], { type: "audio/mpeg" });
      } else {
        // audioStatus "indisponivel" = TTS nem esta habilitado pra este radialista (ver
        // tts_habilitado no backend) -- cair pro /tts abaixo bateria na mesma checagem e falharia
        // igual, sem motivo pra tentar de novo.
        if (audioStatus === "indisponivel") {
          throw new Error(`Audio IA indisponivel: ${audioErro ?? "sem detalhe"}`);
        }
        // Uma falha/timeout pode ter sido cobrada pelo provedor. Não repetir
        // automaticamente uma síntese já tentada pelo backend.
        if (audioStatus === "falhou") {
          throw new ApiError(503, audioErro === "orcamento_ia_esgotado"
            ? "O limite disponível não comporta esta geração. Consulte Assinatura para acompanhar o consumo"
            : "A geração desta voz não foi concluída. Não repetimos a solicitação automaticamente");
        }
        // Áudio pendente é sintetizado com o mesmo perfil Rádio FM.
        // O processamento aguarda o audio completo; o timeout inclui essa etapa.
        // Patrocinador (texto ou audio pre-gravado) e vinheta: buscam o arquivo pronto direto,
        // sem passar texto/tom aqui -- o backend resolve a voz efetiva e cacheia a sintese TTS
        // do patrocinador (ver obter_audio_patrocinador em app/patrocinadores/router.py), porque
        // um spot de anuncio deve soar sempre igual, nao uma nova leitura a cada exibicao.
        audioBlob =
          segmento.tipo === "patrocinador" && segmento.patrocinador_id
            ? await apiFetchBlob(`/patrocinadores/${segmento.patrocinador_id}/audio?radialista_id=${contexto.radialistaId}`)
            : segmento.tipo === "vinheta" && segmento.vinheta_id && segmento.vinheta_audio !== false
              ? await apiFetchBlob(`/biblioteca-audio/${segmento.vinheta_id}/audio`)
              : await apiFetchBlobComTimeout(`/live/${contexto.radialistaId}/tts`, {
                  method: "POST",
                  body: JSON.stringify({
                    perfil_pos_producao: "radio_fm",
                    texto: segmento.fala,
                    bloco_id: segmento.bloco_id,
                    tipo: segmento.tipo,
                    tom: segmento.tom ?? null,
                    texto_anterior: ultimaFalaAtual,
                    programa_id: contexto.programaId,
                }),
              }, 60_000);
      }
      audioUrl = URL.createObjectURL(audioBlob);
      recuperacaoVozRef.current.sucesso();
      if (ativa()) setFalhasAudioConsecutivas(0);
    } catch (err) {
      recuperacaoVozRef.current.falhou();
      // engolir aqui sem log/aviso fazia a fala cair calada pra voz robotica do navegador (ver
      // falarComVozNavegador) sem nenhum indicio de que o TTS/audio do backend falhou.
      console.error("Falha ao gerar audio (TTS/patrocinador/vinheta), mantendo cama musical", err);
      if (ativa()) {
        setErro(err instanceof ApiError ? `${err.message}. Fala pulada; cama musical mantida.` : "Voz IA indisponivel. Fala pulada; cama musical mantida.");
        setFalhasAudioConsecutivas((n) => n + 1);
      }
      audioUrl = null;
      audioBlob = null;
    }

    return { segmento, audioUrl, audioBlob, audiosFalas: null };
  }

  function descartarPreparo() {
    filaPreparoRef.current?.cancelar();
    filaPreparoRef.current = null;
    desvioPrevistoRef.current = 0;
  }

  // Primeiro bloco da fila: o horario_inicio quando a fila nasce no pré-aquecimento do programa
  // agendado (até ANTECEDENCIA_PREPARO_SEGUNDOS antes), senão agora.
  function inicioDaFila(): number {
    const programa = programasTodos.find((p) => p.id === programaIdRef.current);
    const radialista = radialistas.find((r) => r.id === programa?.radialistaId);
    const restante = programa && radialista ? segundosParaInicio(programa, radialista.timezone) : null;
    return Date.now() + (restante !== null && restante <= ANTECEDENCIA_PREPARO_SEGUNDOS ? restante * 1000 : 0);
  }

  function obterFilaPreparo(): FilaPreparo<ContextoPreparo, TextoPreparado, SegmentoPreparado> {
    if (!filaPreparoRef.current) {
      const fila: FilaPreparo<ContextoPreparo, TextoPreparado, SegmentoPreparado> = new FilaPreparo<ContextoPreparo, TextoPreparado, SegmentoPreparado>({
        radialistaId: radialistaIdRef.current!,
        programaId: programaIdRef.current!,
        historicoBase: [...falasProgramaRef.current],
        totalFalas: totalFalasRef.current,
        ultimaFala: falasProgramaRef.current[0]?.fala ?? null,
        inicioBrutoMs: inicioDaFila(),
      }, {
        gerarTexto: (contexto) => prepararTexto(contexto, () => fila.ativa),
        prepararAudio: (texto, contexto) => prepararAudio(texto, contexto, () => fila.ativa),
        contaNaAntecedencia: ({ segmento }) => segmento.tipo !== "vinheta",
        aoCancelar: ({ segmento }) => { void cancelarBloco(segmento); },
        avancar: (contexto, { segmento }) => segmento.tipo === "encerramento" ? null : ({
          ...contexto,
          historicoBase: [segmento, ...contexto.historicoBase].slice(0, 20),
          totalFalas: contexto.totalFalas + (segmento.passos_roteiro ?? 1),
          ultimaFala: segmento.fala,
          inicioBrutoMs: proximoInicioBruto(contexto.inicioBrutoMs, segmento),
        }),
        descartar: (preparado) => {
          if (preparado.audioUrl) URL.revokeObjectURL(preparado.audioUrl);
          preparado.audiosFalas?.forEach((audio) => audio.url && URL.revokeObjectURL(audio.url));
        },
      });
      filaPreparoRef.current = fila;
    }
    return filaPreparoRef.current;
  }

  async function gerarProximaFala(forcar = false) {
    if (
      gerandoFalaRef.current ||
      (!programaAtivoRef.current && !forcar) ||
      !radialistaIdRef.current ||
      !programaIdRef.current
    )
      return;

    const minhaExecucao = ++execucaoAtualRef.current;

    gerandoFalaRef.current = true;
    setGerandoFala(true);
    setErro("");

    let preparado: SegmentoPreparado | null;
    try {
      preparado = await obterFilaPreparo().retirar();
    } catch (erroPreparo) {
      // Fila quebrou (excecao inesperada, nao os fallbacks normais de texto/audio, que ja nao
      // chegam aqui -- ver prepararTexto/prepararAudio). NAO chama pausarPrograma(): isso
      // pararia a musica de fundo e encerraria a transmissao antes do horario_fim. Descarta a
      // fila (poisoned, ver FilaPreparo.contexto) e tenta de novo daqui a pouco, com a cama
      // musical tocando sozinha nesse meio-tempo -- so' o watchdog de horario_fim ou uma pausa
      // manual devem de fato terminar a transmissao mais cedo.
      if (execucaoAtualRef.current === minhaExecucao) {
        if (erroPreparo instanceof ApiError && erroPreparo.status === 409 && /outro player/i.test(erroPreparo.message)) {
          pausarPrograma();
          setErro("Outro player está transmitindo este programa. Acompanhe pelo executor da rádio.");
          return;
        }
        gerandoFalaRef.current = false;
        setGerandoFala(false);
        descartarPreparo();
        setErro("Não foi possível preparar o próximo bloco. Mantendo música de fundo; tentando novamente.");
        if (programaAtivoRef.current) {
          programaTimerRef.current = setTimeout(() => gerarProximaFala(), INTERVALO_RETENTATIVA_FALHA_MS);
        }
      }
      return;
    }

    // usuario clicou "Pausar transmissao" enquanto essa fala/audio ainda estava sendo
    // preparada (busca no backend nao e' cancelavel) -- descarta em vez de por no ar,
    // senao a transmissao "pausada" segue falando/tocando musica mesmo assim.
    if (!preparado || !programaAtivoRef.current || execucaoAtualRef.current !== minhaExecucao) {
      if (preparado) void cancelarBloco(preparado.segmento);
      if (preparado?.audioUrl) URL.revokeObjectURL(preparado.audioUrl);
      preparado?.audiosFalas?.forEach((a) => a.url && URL.revokeObjectURL(a.url));
      if (execucaoAtualRef.current === minhaExecucao) {
        gerandoFalaRef.current = false;
        setGerandoFala(false);
      }
      return;
    }

    const novaFala = adicionarFala(preparado.segmento);
    limparTimerPrograma();

    // retirar() já repôs duas entradas na fila enquanto esta voz era finalizada.

    gerandoFalaRef.current = false;
    setGerandoFala(false);

    const transicao = new AbortController();
    transicaoRef.current = transicao;
    // Assume o bloco durante a pausa, depois do registro do anterior: invertida a ordem, o servidor daria o
    // anterior como interrompido. O áudio só entra com o bloco assumido.
    const assumir = () => informarBloco(novaFala, "reproduzindo").then(() => null, (erro: unknown) => erro ?? new Error());
    let assumido = filaEventosRef.current.then(assumir);
    filaEventosRef.current = assumido;
    const pausaAplicadaMs = pausaAntesDoBloco(novaFala.pausa_antes_ms);
    let podeTocar = await esperarTransicao(pausaAplicadaMs, transicao.signal);
    let falhaAssumir: unknown = podeTocar ? await assumido : null;
    // Cookie perdido não desmonta o player. Ao reconectar, refaz o preparo para o horário atual.
    if (podeTocar && sessaoAoVivoPendente()) {
      setErro("Sessão perdida. Reconecte a sessão para retomar a sequência; a música de fundo continua.");
      while (podeTocar && programaAtivoRef.current && sessaoAoVivoPendente()) {
        podeTocar = await esperarTransicao(500, transicao.signal);
      }
      if (podeTocar) falhaAssumir = new ApiError(409, "Preparo desatualizado após reconectar a sessão");
    }
    // outro player ainda segura a transmissão: a cama segue enquanto o sinal dele não vence
    for (let i = 0; podeTocar && i < TENTATIVAS_OUTRO_PLAYER && conflito(falhaAssumir, /outro player/i); i++) {
      setErro("Outro player está transmitindo este programa. Aguardando a vez, com a música de fundo.");
      podeTocar = await esperarTransicao(ESPERA_OUTRO_PLAYER_MS, transicao.signal);
      if (!podeTocar) break;
      assumido = assumir();
      falhaAssumir = await assumido;
      if (!falhaAssumir) setErro("");
    }
    // pausar ou pular enquanto o servidor respondia também cancela
    podeTocar = podeTocar && !transicao.signal.aborted;
    if (transicaoRef.current === transicao) transicaoRef.current = null;
    const desvio = medirDesvio(novaFala.inicio_bruto_ms, Date.now(), pausaAplicadaMs);
    if (podeTocar && desvio !== null) desvioPrevistoRef.current = desvio;
    if (!podeTocar || !programaAtivoRef.current || execucaoAtualRef.current !== minhaExecucao) {
      if (preparado.audioUrl) URL.revokeObjectURL(preparado.audioUrl);
      preparado.audiosFalas?.forEach((a) => a.url && URL.revokeObjectURL(a.url));
      atualizarDuracaoFala(novaFala.id, 0);
      // se o servidor já o deu como no ar, cancelar não vale: registra a interrupção, sem faixa tocada
      filaEventosRef.current = assumido.then((falha) => falha
        ? cancelarBloco(novaFala)
        : informarBloco(novaFala, "interrompido", { tentativas: [] })).catch(() => {});
      if (novaFala.pedido_id && novaFala.pedido_token && novaFala.pedido_programa_id) {
        try {
          await confirmarParticipacao(novaFala, "interrompido");
        } catch {
          setErro("Não foi possível confirmar a interrupção da participação. Confira o pedido na fila.");
        }
      }
      return;
    }

    if (falhaAssumir) {
      void cancelarBloco(novaFala);
      if (preparado.audioUrl) URL.revokeObjectURL(preparado.audioUrl);
      preparado.audiosFalas?.forEach(a => a.url && URL.revokeObjectURL(a.url));
      // preparo vencido ou descartado no servidor: gera outro em vez de parar a transmissão
      if (conflito(falhaAssumir, /preparo|token/i) && preparosPerdidosRef.current < MAX_PREPAROS_PERDIDOS) {
        preparosPerdidosRef.current += 1;
        descartarPreparo();
        programaTimerRef.current = setTimeout(() => gerarProximaFala(), INTERVALO_PROGRAMA_MS);
        return;
      }
      setErro("Não foi possível assumir a reprodução deste bloco. Confira se há outro player transmitindo.");
      programaAtivoRef.current = false;
      setProgramaAtivo(false);
      pararMusicaFundo();
      return;
    }
    preparosPerdidosRef.current = 0;
    let ultimoTick = Date.now();
    const relatar = (evento: DiagnosticoPlayer["evento"]) => {
      const agora = Date.now();
      const voz = audioFalaRef.current?.currentTime;
      void informarBloco(novaFala, "heartbeat", { diagnostico: {
        evento, visibilidade: document.hidden ? "hidden" : "visible", online: navigator.onLine,
        atraso_timer_ms: evento === "heartbeat" ? Math.min(86_400_000, Math.max(0, agora - ultimoTick - 20_000)) : 0,
        executor: !!window.locufyExecutor, voz_s: Number.isFinite(voz) ? voz : undefined,
      } }).catch(() => {});
      if (evento === "heartbeat") ultimoTick = agora;
    };
    const heartbeatBloco = novaFala.bloco_id ? setInterval(() => relatar("heartbeat"), 20_000) : null;
    const eventosCiclo = ["visibilitychange", "pagehide", "online", "offline"] as const;
    const aoCiclo = (evento: Event) => relatar(evento.type as typeof eventosCiclo[number]);
    if (novaFala.bloco_id) {
      document.addEventListener("visibilitychange", aoCiclo);
      for (const nome of eventosCiclo.slice(1)) window.addEventListener(nome, aoCiclo);
    }

    if (preparado.audioBlob) gravacaoBlobsRef.current.push(preparado.audioBlob);
    preparado.audiosFalas?.forEach((a) => a.blob && gravacaoBlobsRef.current.push(a.blob));

    // Duracao REAL do bloco inteiro: soma o tempo de ar de cada musica + cada fala que
    // compoe ele (medido no relogio de parede por reproduzirAudioPreparado/tocarMusica),
    // em vez de uma estimativa -- grava no historico ao final (ver atualizarDuracaoFala).
    let duracaoBlocoSegundos = 0;
    let participacaoConcluida = false;
    let falaDoBlocoConcluida = !novaFala.fala.trim();
    let linhasConcluidas = 0;
    falhasBlocoRef.current = [];
    tentativasBlocoRef.current = [];
    silenciosBlocoRef.current = [];
    const faixasExecutadas: MusicaBloco[] = [];

    if (novaFala.video_id) {
      try {
        // bloco pode ter mais de uma musica (o agente decidiu emendar) --
        // toca todas seguidas, sem nova fala entre elas, pra manter o embalo
        const bloco: MusicaBloco[] =
          novaFala.musicas && novaFala.musicas.length > 0
            ? novaFala.musicas
            : [
                {
                  video_id: novaFala.video_id,
                  titulo: novaFala.titulo_musica ?? "",
                  inicio_segundos: novaFala.inicio_segundos ?? 0,
                  fim_segundos: novaFala.fim_segundos ?? null,
                  duracao_segundos: novaFala.duracao_segundos,
                },
              ];
        // fala curta de uma voz so' cabendo na introducao da 1a musica: vai por cima dela em vez de antes
        let falaSobreIntro: FalaSobreIntro | null = null;
        if (
          novaFala.tipo !== "encerramento" && novaFala.fala.trim() && preparado.audioUrl &&
          !(preparado.audiosFalas && preparado.audiosFalas.length > 0) &&
          bloco[0].inicio_vocal_segundos != null && paginaTemInteracao()
        ) {
          const plano = planejarFalaSobreIntro({
            inicioSegundos: bloco[0].inicio_segundos,
            inicioVocalSegundos: bloco[0].inicio_vocal_segundos,
            duracaoFalaSegundos: await medirDuracaoAudio(preparado.audioUrl),
          });
          if (plano) {
            falaSobreIntro = criarFalaSobreIntro(plano, preparado.audioUrl, novaFala.fala, () => { falaDoBlocoConcluida = true; });
          }
        }
        // bloco de fala (ate' dialogo multi-voz) tambem pode trazer musica: a que o locutor
        // citou na fala toca logo depois dela (ver _musicas_citadas_na_fala no backend)
        if (falaSobreIntro) {
          // a fala toca por cima da introducao (ver tocarMusicaComSubstituta): nada a tocar antes da musica
        } else if (preparado.audiosFalas && preparado.audiosFalas.length > 0) {
          duracaoBlocoSegundos += await reproduzirGrupoDeFalas(
            preparado.audiosFalas,
            () => programaAtivoRef.current && execucaoAtualRef.current === minhaExecucao,
            (audio, i) => reproduzirAudioPreparado(audio.url, novaFala.falas?.[i]?.texto ?? novaFala.fala, () => { linhasConcluidas++; }, false),
            duckMusicaFundo,
          );
        } else {
          duracaoBlocoSegundos += await reproduzirAudioPreparado(preparado.audioUrl, novaFala.fala, () => {
            falaDoBlocoConcluida = true;
          });
        }
        for (const [indice, musica] of bloco.entries()) {
          if (!programaAtivoRef.current || execucaoAtualRef.current !== minhaExecucao) break;
          duracaoBlocoSegundos += await tocarMusicaComSubstituta(
            musica,
            () => programaAtivoRef.current && execucaoAtualRef.current === minhaExecucao,
            (executada) => {
              faixasExecutadas.push(executada);
              if (!novaFala.pedido_id || executada.video_id === musica.video_id || executada.titulo === musica.titulo) {
                participacaoConcluida = faixasExecutadas.length === bloco.length;
              }
            },
            indice === 0 ? falaSobreIntro : null,
            // dentro do bloco vem outra música; depois da última, o próximo bloco já preparado
            () => indice === bloco.length - 1 && comecaPorVoz(filaPreparoRef.current?.espiar()),
          );
        }
        // a fala sobre a introducao ja' acabou (ou foi cortada) quando a musica termina; so' garante que o
        // bloco nao fecha antes dela e que o as-run/historico veem o fim real. Seu tempo ja' esta' dentro do
        // tempo da musica (sobreposto), por isso nao soma em duracaoBlocoSegundos.
        if (falaSobreIntro?.emAndamento) await falaSobreIntro.emAndamento;
      } catch (err) {
        // segue o programa mesmo se a musica falhar ao tocar -- loga pra dar pra
        // diagnosticar depois (sem isso o bloco so' pulava direto, sem pista nenhuma)
        console.error("Falha ao tocar bloco de musica:", err);
      }
    } else if (novaFala.tipo === "pausa") {
      // O tempo deste bloco já passou em pausa_antes_ms, com a cama musical ligada.
      participacaoConcluida = true;
    } else if (preparado.audiosFalas && preparado.audiosFalas.length > 0) {
      // dialogo multi-voz: toca uma linha de cada vez, na voz de quem falou
      duracaoBlocoSegundos += await reproduzirGrupoDeFalas(
        preparado.audiosFalas,
        () => programaAtivoRef.current && execucaoAtualRef.current === minhaExecucao,
        (audio, i) => reproduzirAudioPreparado(
          audio.url, novaFala.falas?.[i]?.texto ?? novaFala.fala, () => { linhasConcluidas++; }, false,
        ),
        duckMusicaFundo,
      );
    } else {
      duracaoBlocoSegundos += await reproduzirAudioPreparado(preparado.audioUrl, novaFala.fala, () => { participacaoConcluida = true; falaDoBlocoConcluida = true; });
    }
    if (preparado.audiosFalas?.length && !novaFala.video_id) {
      participacaoConcluida = linhasConcluidas === preparado.audiosFalas.length;
    }
    if (preparado.audiosFalas?.length) falaDoBlocoConcluida = linhasConcluidas === preparado.audiosFalas.length;
    if (novaFala.pedido_id && novaFala.pedido_token && novaFala.pedido_programa_id) {
      const interrompido = execucaoAtualRef.current !== minhaExecucao || !programaAtivoRef.current;
      const desfecho = participacaoConcluida ? "executado" : interrompido ? "interrompido" : "falhou";
      filaEventosRef.current = filaEventosRef.current.then(() => confirmarParticipacao(novaFala, desfecho)).catch(() => {
        setErro("Não foi possível confirmar o resultado da participação. Confira o pedido na fila antes de reenfileirar.");
      });
    }

    if (heartbeatBloco) clearInterval(heartbeatBloco);
    document.removeEventListener("visibilitychange", aoCiclo);
    for (const nome of eventosCiclo.slice(1)) window.removeEventListener(nome, aoCiclo);
    const resultadoBloco: ResultadoBloco = participacaoConcluida && falaDoBlocoConcluida ? "concluido" :
      execucaoAtualRef.current !== minhaExecucao || !programaAtivoRef.current ? "interrompido" : "falhou";
    // F11: o as-run só conta como ao ar o que o player relata, em todo tipo de bloco (fala, multi-voz,
    // vinheta, patrocinador, música).
    const statusAsRun = statusAsRunDoBloco(resultadoBloco);
    if (statusAsRun && radialistaIdRef.current && programaIdRef.current) {
      relatarAsRun(radialistaIdRef.current, programaIdRef.current, novaFala.as_run_evento_id, statusAsRun).catch(() => {});
    }
    // os valores são copiados agora: o bloco seguinte já reusa as refs enquanto este registro sobe
    const registro = {
      duracao_s: Math.round(duracaoBlocoSegundos * 1000) / 1000,
      motivo: falhasBlocoRef.current[0] ?? (resultadoBloco === "falhou" ? "audio_incompleto" : undefined),
      falhas: falhasBlocoRef.current.slice(0, 8),
      faixas_executadas: faixasExecutadas,
      tentativas: novaFala.video_id ? tentativasBlocoRef.current.slice(0, 8) : undefined,
      silencios: silenciosBlocoRef.current.slice(0, 8),
      cama: bgSessaoRef.current?.titulo || undefined,
    };
    filaEventosRef.current = filaEventosRef.current.then(() => informarBloco(novaFala, resultadoBloco, registro)).catch(() => {
      setErro("O resultado deste bloco não foi confirmado. O contexto do atendimento não foi atualizado.");
    });
    atualizarDuracaoFala(novaFala.id, duracaoBlocoSegundos);
    if (novaFala.video_id) {
      const atualizadas = falasProgramaRef.current.map(f => f.id === novaFala.id ? {
        ...f, musicas: faixasExecutadas, video_id: faixasExecutadas[0]?.video_id ?? null,
        titulo_musica: faixasExecutadas[0]?.titulo ?? null,
        nao_tocaram: novaFala.fala.trim() ? anunciadasQueNaoTocaram(novaFala, tentativasBlocoRef.current) : [],
      } : f);
      falasProgramaRef.current = atualizadas;
      setFalasPrograma(atualizadas);
    }

    // execucao foi "pulada" (pularFala disparou uma nova) enquanto essa tocava --
    // quem continua o loop a partir daqui e' a execucao nova, nao essa
    if (execucaoAtualRef.current !== minhaExecucao) return;

    if (novaFala.tipo === "encerramento") {
      // Vinheta de encerramento do programa (fora da estrutura_blocos) fecha a transmissao
      // logo depois da despedida.
      if (novaFala.vinheta_encerramento_id && programaAtivoRef.current) {
        const blocoVinheta = novaFala.vinheta_encerramento_bloco;
        const radialistaId = radialistaIdRef.current;
        const programaId = programaIdRef.current;
        const audioVinheta = await obterAudioVinhetaEncerramento(novaFala);
        if (execucaoAtualRef.current !== minhaExecucao) return;
        let terminou = false;
        let duracaoVinheta = 0;
        // A peça final tem execução própria; baixar o arquivo não confirma que ele tocou.
        await filaEventosRef.current;
        if (execucaoAtualRef.current !== minhaExecucao) {
          if (audioVinheta) URL.revokeObjectURL(audioVinheta);
          return;
        }
        if (blocoVinheta) await informarBloco(blocoVinheta, "reproduzindo").catch(() => {
          setErro("Não foi possível registrar o início da vinheta de encerramento.");
        });
        if (audioVinheta) {
          duracaoVinheta = await reproduzirAudioPreparado(audioVinheta, novaFala.vinheta_encerramento_texto ?? "", () => { terminou = true; });
          URL.revokeObjectURL(audioVinheta);
        }
        const resultadoVinheta = terminou ? "concluido" :
          execucaoAtualRef.current !== minhaExecucao || !programaAtivoRef.current ? "interrompido" : "falhou";
        if (blocoVinheta) {
          const status = statusAsRunDoBloco(resultadoVinheta);
          await informarBloco(blocoVinheta, resultadoVinheta, { duracao_s: duracaoVinheta,
            motivo: !audioVinheta ? "audio_indisponivel" : undefined }).catch(() => {
              setErro("O resultado da vinheta de encerramento não foi confirmado.");
            });
          if (status && radialistaId && programaId) {
            await relatarAsRun(radialistaId, programaId, blocoVinheta.as_run_evento_id, status).catch(() => {
              setErro("A vinheta de encerramento ficou sem confirmação no as-run.");
            });
          }
        }
        if (execucaoAtualRef.current !== minhaExecucao) return;
      }
      // No início agendado, o encerramento pode terminar alguns segundos/minutos
      // antes do hard time. Não gera outro bloco e mantém somente a cama musical;
      // o watchdog abaixo encerra no horário exato. Transmissão manual conserva o
      // comportamento anterior e para logo depois da vinheta.
      const selecionado = programasTodos.find((p) => p.id === programaIdRef.current) ?? null;
      const radialistaDoSelecionado = radialistas.find((r) => r.id === selecionado?.radialistaId) ?? null;
      if (deveManterFundoAteFim(
        iniciadoPeloAgendamentoRef.current,
        selecionado,
        radialistaDoSelecionado?.timezone ?? null,
      )) return;
      pausarPrograma();
      return;
    }

    if (programaAtivoRef.current) {
      // O próximo conteúdo já recebe sua própria pausa_antes_ms. Não somar outra espera aqui.
      programaTimerRef.current = setTimeout(() => gerarProximaFala(), INTERVALO_PROGRAMA_MS);
    }
  }

  // Vinheta de encerramento: arquivo mixado quando pronto; senao o texto dela via TTS normal
  // (sem trilha). Qualquer falha so' pula a vinheta -- o programa encerra do mesmo jeito.
  async function obterAudioVinhetaEncerramento(fala: ProgramSegment): Promise<string | null> {
    try {
      const blob = fala.vinheta_encerramento_audio
        ? await apiFetchBlob(`/biblioteca-audio/${fala.vinheta_encerramento_id}/audio`)
        : fala.vinheta_encerramento_texto && radialistaIdRef.current
          ? await apiFetchBlobComTimeout(`/live/${radialistaIdRef.current}/tts`, {
              method: "POST",
              body: JSON.stringify({
                perfil_pos_producao: "radio_fm",
                texto: fala.vinheta_encerramento_texto,
                tipo: "encerramento",
                programa_id: programaIdRef.current,
              }),
            }, 60_000)
          : null;
      if (!blob) return null;
      gravacaoBlobsRef.current.push(blob);
      return URL.createObjectURL(blob);
    } catch (err) {
      console.error("Falha ao preparar a vinheta de encerramento, encerrando sem ela", err);
      return null;
    }
  }

  // corta a fala/musica atual na hora e vai pro proximo bloco (botao "Proxima
  // fala") -- diferente de deixar o loop normal seguir sozinho ate o fim do audio.
  function pularFala() {
    if (!programaAtivoRef.current || gerandoFalaRef.current) return;
    limparTimerPrograma();
    pararFala();
    musicStopRef.current?.();
    pararPassagem();
    gerarProximaFala(true);
  }

  // clique num item do Cartwall/Biblioteca durante a transmissao: corta a fala/musica
  // atual na hora e poe esse audio no ar (em vez de so tocar "por cima", ducking, como
  // o preview isolado desses paineis faz) -- depois volta pro loop normal sozinho.
  async function inserirNaTransmissao(item: { id: number; nome: string }) {
    if (!programaAtivoRef.current || !radialistaIdRef.current || !programaIdRef.current) return;

    const minhaExecucao = ++execucaoAtualRef.current;
    limparTimerPrograma();
    pararFala();
    musicStopRef.current?.();
    pararPassagem();
    descartarPreparo();

    gerandoFalaRef.current = true;
    setGerandoFala(true);
    setErro("");

    let audioUrl: string | null = null;
    let audioBlob: Blob | null = null;
    try {
      audioBlob = await apiFetchBlob(`/biblioteca-audio/${item.id}/audio`);
      audioUrl = URL.createObjectURL(audioBlob);
    } catch (err) {
      if (execucaoAtualRef.current === minhaExecucao) setErro(err instanceof ApiError ? err.message : "Erro ao tocar audio");
    }

    if (!programaAtivoRef.current || execucaoAtualRef.current !== minhaExecucao) {
      if (audioUrl) URL.revokeObjectURL(audioUrl);
      return;
    }
    gerandoFalaRef.current = false;
    setGerandoFala(false);

    const novaFala = adicionarFala({
      tipo: "vinheta",
      fala: item.nome,
      criado_em: new Date().toISOString(),
      origem: "manual",
      vinheta_id: item.id,
    });

    if (audioBlob) gravacaoBlobsRef.current.push(audioBlob);

    // A inserção manual muda o contexto. Refaz a fila durante a vinheta.
    if (programaAtivoRef.current) {
      obterFilaPreparo().preencher();
    }

    const duracaoSegundos = await reproduzirAudioPreparado(audioUrl, novaFala.fala);
    atualizarDuracaoFala(novaFala.id, duracaoSegundos);

    if (execucaoAtualRef.current !== minhaExecucao) return;

    if (programaAtivoRef.current) {
      programaTimerRef.current = setTimeout(() => gerarProximaFala(), INTERVALO_PROGRAMA_MS);
    }
  }

  function iniciarPrograma(peloAgendamento = false) {
    if (programaAtivoRef.current) return;
    if (!radialistaIdRef.current || !programaIdRef.current) {
      setErro("Selecione um programa antes de iniciar.");
      return;
    }
    limparTimerPrograma();
    // "=== true" de proposito, nao so' truthy: se algum dia esta funcao voltar a ser usada
    // direto como handler de evento (ex.: onIniciar={engine.iniciarPrograma} num onClick, sem
    // arrow function no meio), o SyntheticEvent do React cai aqui como primeiro argumento --
    // um objeto e' sempre truthy, e uma transmissao manual seria tratada como se o watchdog de
    // horario agendado tivesse ligado ela (ver verificarFimPontual/iniciadoPeloAgendamentoRef),
    // pausando sozinha ~1s depois fora do horario configurado do programa. So' o literal `true`
    // (passado explicitamente por selecionarPrograma) deve contar como "foi o agendamento".
    const programaDaTransmissao = programasTodos.find((p) => p.id === programaIdRef.current) ?? null;
    const radialistaDaTransmissao = radialistas.find((r) => r.id === programaDaTransmissao?.radialistaId) ?? null;
    iniciadoPeloAgendamentoRef.current = iniciadoNaGrade(
      peloAgendamento === true,
      programaDaTransmissao,
      radialistaDaTransmissao?.timezone ?? null,
    );
    fadeFimIniciadoRef.current = false;
    programaAtivoRef.current = true;
    setProgramaAtivo(true);
    gravacaoBlobsRef.current = [];
    setAvisoGravacao("");
    gravacaoAbaRef.current?.cancelar();
    gravacaoAbaRef.current = null;
    // Captura da aba pede gesto do usuário: só no clique manual (início por agendamento não tem).
    if (peloAgendamento !== true && capturaDeAbaSuportada()) {
      iniciarGravacaoAba(() => setAvisoGravacao("Compartilhamento da aba encerrado: o MP3 final terá só as falas."))
        .then((g) => {
          if (programaAtivoRef.current) gravacaoAbaRef.current = g;
          else g.cancelar();
        })
        .catch(() =>
          setAvisoGravacao("Áudio da aba não compartilhado: o MP3 final terá só as falas, sem música."),
        );
    } else {
      setAvisoGravacao("Sem captura da aba neste início: o MP3 final terá só as falas, sem música.");
    }
    // de novo aqui: a sondagem da montagem pode ter rodado antes da configuracao do navegador
    // valer (ou a pagina ganhou permissao depois); e' barata e so' toca silencio.
    void sondarAutoplayComSom();
    iniciarMusicaFundo();
    gerarProximaFala(true);
  }

  function baixarArquivo(blob: Blob, nomeArquivo: string) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = nomeArquivo;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  }

  // Programa completo em MP3 (música, vinhetas e falas como foram ao ar), vindo da captura da
  // aba. Sem captura (recusada, agendamento, navegador sem suporte) ou se a conversão falhar,
  // cai no que existia: só as falas/vinhetas TTS emendadas.
  async function exportarGravacao() {
    const blocos = gravacaoBlobsRef.current;
    gravacaoBlobsRef.current = [];
    const captura = gravacaoAbaRef.current;
    gravacaoAbaRef.current = null;

    const programaAtual = programasTodos.find((p) => p.id === programaIdRef.current);
    const carimbo = new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-");
    const nomeArquivo = `${(programaAtual?.nome || "programa").replace(/[^a-zA-Z0-9-_]+/g, "_")}-${carimbo}.mp3`;

    if (captura) {
      setAvisoGravacao("Gerando o MP3 do programa completo…");
      try {
        baixarArquivo(await captura.finalizar(programaIdRef.current ?? undefined), nomeArquivo);
        setAvisoGravacao(`Programa completo exportado: ${nomeArquivo}`);
        setTimeout(() => setAvisoGravacao(""), 6000);
        return;
      } catch (err) {
        console.error("Falha ao gerar o MP3 do programa completo, exportando só as falas", err);
        setAvisoGravacao("Não foi possível gerar o programa completo; exportando só as falas.");
      }
    }

    if (blocos.length === 0) return;
    baixarArquivo(new Blob(blocos, { type: "audio/mpeg" }), nomeArquivo);
    setAvisoGravacao(`Gravacao exportada (só falas): ${nomeArquivo}`);
    setTimeout(() => setAvisoGravacao(""), 6000);
  }

  function pausarPrograma(exportar = false) {
    limparTimerPrograma();
    execucaoAtualRef.current += 1;
    gerandoFalaRef.current = false;
    setGerandoFala(false);
    programaAtivoRef.current = false;
    iniciadoPeloAgendamentoRef.current = false;
    setProgramaAtivo(false);
    setAbaEmSegundoPlano(false);
    setFalhasAudioConsecutivas(0);
    pararFala();
    musicStopRef.current?.();
    pararPassagem();
    pararMusicaFundo();
    descartarPreparo();

    if (exportar) void exportarGravacao();
    else {
      gravacaoAbaRef.current?.cancelar();
      gravacaoAbaRef.current = null;
    }

    // marca a ocorrencia atual como "ja tratada" pra pausa manual nao ser
    // reiniciada de imediato pelo checador de horario agendado
    const selecionado = programasTodos.find((p) => p.id === programaIdRef.current);
    const radialistaDoSelecionado = radialistas.find((r) => r.id === selecionado?.radialistaId);
    if (selecionado && radialistaDoSelecionado && programaNoAr(selecionado, radialistaDoSelecionado.timezone)) {
      ultimoDisparoAutomaticoRef.current = `${selecionado.id}-${new Date().toDateString()}`;
    }
  }

  useEffect(() => {
    return () => {
      programaAtivoRef.current = false;
      limparTimerPrograma();
      pararFala();
      musicStopRef.current?.();
      pararPassagem();
      pararMusicaFundo();
      destruirPlayer(playerFundo);
      destruirPlayer(playerMusica);
      descartarPreparo();
    };
  }, []);

  // radialista/programa selecionado foi excluido (via modal de edicao) -- para a transmissao
  // e limpa a selecao pra nao ficar referenciando um id que nao existe mais.
  function limparRadialistaEPrograma() {
    pausarPrograma();
    radialistaIdRef.current = null;
    programaIdRef.current = null;
    setRadialistaId(null);
    setProgramaId(null);
  }

  function limparPrograma() {
    pausarPrograma();
    programaIdRef.current = null;
    setProgramaId(null);
  }

  // so inicia o programa sozinho quando o horario agendado de algum
  // programa cadastrado (de qualquer radialista) comecar; inicio manual
  // exige selecionar o programa e clicar em "Comecar transmissao"
  useEffect(() => {
    if (carregandoProgramas || programasTodos.length === 0) return;

    function verificarHorarioAgendado() {
      if (programaAtivoRef.current) return;

      const atual = programasTodos.find((p) => {
        const radialista = radialistas.find((r) => r.id === p.radialistaId);
        return radialista ? programaNoAr(p, radialista.timezone) : false;
      });
      if (atual) {
        const chave = `${atual.id}-${new Date().toDateString()}`;
        if (ultimoDisparoAutomaticoRef.current === chave) return;

        ultimoDisparoAutomaticoRef.current = chave;
        selecionarPrograma(atual, true);
        return;
      }

      // Nenhum programa no ar ainda: pre-aquece o proximo a entrar dentro de
      // ANTECEDENCIA_PREPARO_SEGUNDOS, pra quando o horario chegar (bloco acima) o 1o bloco
      // ja estar pronto (ver preencher()/jaPreAquecendoEsteMesmo em selecionarPrograma).
      const proximo = programasTodos.find((p) => {
        const radialista = radialistas.find((r) => r.id === p.radialistaId);
        if (!radialista) return false;
        const restante = segundosParaInicio(p, radialista.timezone);
        return restante !== null && restante <= ANTECEDENCIA_PREPARO_SEGUNDOS;
      });
      if (!proximo) return;

      const chaveProximo = `${proximo.id}-${new Date().toDateString()}`;
      if (preAquecidoAgendadoRef.current === chaveProximo) return;

      preAquecidoAgendadoRef.current = chaveProximo;
      selecionarPrograma(proximo);
    }

    // Início pontual: o polling de 15 s atrasaria a abertura (hard time das 00:00 do relógio) em até
    // 15 s. Com um programa a até ANTECEDENCIA_PREPARO_SEGUNDOS de começar, um timer dispara a
    // verificação exatamente no horario_inicio.
    let timerInicio: ReturnType<typeof setTimeout> | null = null;
    function agendarInicioPontual() {
      if (timerInicio || programaAtivoRef.current) return;
      const restantes = programasTodos
        .map((p) => {
          const radialista = radialistas.find((r) => r.id === p.radialistaId);
          return radialista ? segundosParaInicio(p, radialista.timezone) : null;
        })
        .filter((r): r is number => r !== null && r <= ANTECEDENCIA_PREPARO_SEGUNDOS);
      if (restantes.length === 0) return;
      timerInicio = setTimeout(() => {
        timerInicio = null;
        verificarHorarioAgendado();
      }, Math.min(...restantes) * 1000);
    }

    function verificarEAgendar() {
      verificarHorarioAgendado();
      agendarInicioPontual();
    }

    verificarEAgendar();
    const intervalo = setInterval(verificarEAgendar, 15000);
    return () => {
      clearInterval(intervalo);
      if (timerInicio) clearTimeout(timerInicio);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [carregandoProgramas, programasTodos, radialistas]);

  // corte pontual no horario_fim: a fala de "encerramento" (ver gerarProximaFala) e' so'
  // um aviso gerado perto do fim, mas espera a musica/fala atual acabar de tocar antes de
  // ir ao ar -- sem isso o programa podia passar do horario com uma musica ainda rolando.
  // Esse watchdog roda em paralelo e corta na hora (pausarPrograma para musica e fala em
  // andamento), independente do que estiver no ar.
  //
  // So' se aplica a transmissao que o PROPRIO watchdog de horario agendado ligou (ver
  // verificarHorarioAgendado/iniciadoPeloAgendamentoRef) -- pra essa, "saiu do horario
  // configurado" so' pode significar "passou do horario_fim de hoje", entao cortar faz
  // sentido. Transmissao iniciada manualmente (clique em "Comecar transmissao") pode ser
  // fora do horario configurado do programa de proposito (teste, demo, plantao fora da
  // grade normal) -- programaNoAr() dava falso desde o primeiro segundo nesse caso, e o
  // watchdog pausava a transmissao sozinha ~1s depois de comecar, sem aviso nenhum pro
  // operador (so' descobria lendo o codigo). Transmissao manual so' para quando o operador
  // clicar em pausar.
  useEffect(() => {
    if (!programaAtivo || !iniciadoPeloAgendamentoRef.current) return;

    function verificarFimPontual() {
      const selecionado = programasTodos.find((p) => p.id === programaIdRef.current);
      const radialistaDoSelecionado = radialistas.find((r) => r.id === selecionado?.radialistaId);
      if (!selecionado || !radialistaDoSelecionado) return;
      if (!programaNoAr(selecionado, radialistaDoSelecionado.timezone)) {
        pausarPrograma();
        return;
      }
      // A cama que segura o programa até a hora cheia some em fade nos últimos segundos, não em corte seco.
      const falta = segundosParaFim(selecionado, radialistaDoSelecionado.timezone);
      if (falta !== null && falta <= FADE_FIM_PROGRAMA_S && bgProntoRef.current && !fadeFimIniciadoRef.current) {
        fadeFimIniciadoRef.current = true;
        fadeVolumeYoutube(playerCama(), bgFadeIntervalRef, 0, FADE_FIM_PROGRAMA_S * 1000);
      }
    }

    const intervalo = setInterval(verificarFimPontual, 1000);
    return () => clearInterval(intervalo);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [programaAtivo, programasTodos, radialistas]);

  const programaSelecionado = programasTodos.find((p) => p.id === programaId) ?? null;
  const radialistaSelecionado = programaSelecionado
    ? radialistas.find((r) => r.id === programaSelecionado.radialistaId) ?? null
    : null;
  const aoVivoAtivo = radialistaSelecionado?.ativo !== false && Boolean(radioConta?.wuzapi_token);
  const programaSelecionadoNoAr =
    programaSelecionado !== null &&
    radialistaSelecionado !== null &&
    programaNoAr(programaSelecionado, radialistaSelecionado.timezone);

  return {
    // estado pra renderizacao
    radialistas,
    radialistaId,
    programasTodos,
    carregandoProgramas,
    programaId,
    programaAtivo,
    gerandoFala,
    falasPrograma,
    erro,
    falhasAudioConsecutivas,
    avisoGravacao,
    abaEmSegundoPlano,
    audioBloqueado,
    liberarAudio,
    musicaAtual,
    musicaFimSegundos,
    estagioAtual,
    totalFalas,
    programaSelecionado,
    radialistaSelecionado,
    programaSelecionadoNoAr,
    aoVivoAtivo,

    // acoes
    carregarRadialistasEProgramas,
    selecionarPrograma,
    iniciarPrograma,
    pausarPrograma,
    gerarProximaFala,
    pularFala,
    inserirNaTransmissao,
    limparRadialistaEPrograma,
    limparPrograma,

    // pra cartwall/transport reaproveitarem sem reimplementar
    duckMusicaFundo,
    musicPlayerRef,
    audioFalaRef,
    bgPlayerRef,
  };
}
