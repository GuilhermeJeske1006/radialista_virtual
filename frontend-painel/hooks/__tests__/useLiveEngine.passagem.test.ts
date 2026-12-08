import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useLiveEngine } from "../useLiveEngine";
import { PROGRAMA_VAZIO } from "../../lib/types";

// Passagens rápidas: num fade-out a faixa sai no ponto de passagem, a voz entra por cima do final, uma assinatura
// separa duas músicas e os avisos ao servidor saem em ordem sem segurar o áudio.

const mocks = vi.hoisted(() => ({ api: vi.fn(), proxima: vi.fn(), tts: vi.fn(), arquivo: vi.fn() }));
vi.mock("../../lib/api", () => ({
  apiFetch: mocks.api, apiFetchComTimeout: mocks.proxima,
  apiFetchBlob: mocks.arquivo, apiFetchBlobComTimeout: mocks.tts,
  ApiError: class extends Error {},
}));
vi.mock("../../lib/radialistas", () => ({ setRadialistaAtualId: vi.fn() }));

type Eventos = {
  onStateChange: (e: { data: number; target: PlayerTeste }) => void;
  onReady: (e: { target: PlayerTeste }) => void;
};
const players: PlayerTeste[] = [];
class PlayerTeste {
  posicao = 0;
  constructor(_id: string, public config: { events: Eventos }) { players.push(this); }
  loadVideoById = vi.fn(() => { this.posicao = 0; });
  stopVideo = vi.fn();
  destroy() {}
  mute() {}
  unMute() {}
  setVolume() {}
  playVideo() {}
  pauseVideo() {}
  getVolume() { return 100; }
  getCurrentTime() { return this.posicao; }
  getDuration() { return 240; }
  pronto() { this.config.events.onReady({ target: this }); }
  tocando() { this.config.events.onStateChange({ data: 1, target: this }); }
}

const audios: string[] = [];
class AudioTeste {
  onended: (() => void) | null = null;
  volume = 0;
  ended = false;
  constructor(public src: string) { audios.push(src); }
  addEventListener() {}
  play = vi.fn(() => Promise.resolve());
  pause() {}
}

const musica = (video: string, extra = {}) => ({
  tipo: "musica", fala: "", video_id: video, titulo_musica: video, criado_em: new Date().toISOString(),
  audio_status: "nao_aplicavel", pausa_antes_ms: 0, bloco_id: 10, bloco_token: "t10", bloco_programa_id: 1,
  musicas: [{ video_id: video, titulo: video, fim_segundos: 200, tipo_final: "fade" }], ...extra,
});
const falado = { tipo: "comentario", fala: "Que clássico.", criado_em: new Date().toISOString(),
  audio_base64: btoa("voz"), pausa_antes_ms: 0, bloco_id: 11, bloco_token: "t11", bloco_programa_id: 1 };

const eventos = () => mocks.api.mock.calls
  .filter(([path]) => String(path).endsWith("/eventos"))
  .map(([path, init]) => {
    const corpo = JSON.parse(String(init.body));
    return `${String(path).split("/").at(-2)}:${corpo.estado}`;
  });

let recusas: { status: number; message: string }[] = [];
let cama: object | null = null;

beforeEach(() => {
  vi.useFakeTimers();
  vi.resetAllMocks();
  players.length = 0;
  audios.length = 0;
  recusas = [];
  cama = null;
  mocks.api.mockImplementation((path: string) => {
    if (path === "/config/radialistas") return Promise.resolve([{ id: 1, nome_locutor: "Ana", timezone: "UTC" }]);
    if (path === "/config/radialistas/1/programas") return Promise.resolve([
      { ...PROGRAMA_VAZIO, id: 1, radio_config_id: 1, ativo: false },
    ]);
    if (path === "/config/radio") return Promise.resolve({});
    if (path.endsWith("/preparo")) return Promise.resolve({ disponivel: false });
    if (path.endsWith("/musica-fundo") && cama) return Promise.resolve(cama);
    if (path.endsWith("/eventos") && recusas.length) return Promise.reject(recusas.shift());
    if (path.includes("/ouvintes/transmissao/")) return Promise.resolve({ estado: "ok" });
    return Promise.reject(new Error("Sem cama musical neste teste"));
  });
  mocks.proxima.mockImplementation(() => new Promise(() => {}));
  mocks.tts.mockImplementation(() => new Promise(() => {}));
  vi.stubGlobal("Audio", AudioTeste);
  vi.stubGlobal("YT", { Player: PlayerTeste, PlayerState: { ENDED: 0, PLAYING: 1 } });
  vi.stubGlobal("navigator", Object.assign(navigator, { userActivation: { hasBeenActive: true, isActive: true } }));
  let id = 0;
  vi.stubGlobal("URL", Object.assign(URL, {
    createObjectURL: vi.fn(() => `blob:${++id}`), revokeObjectURL: vi.fn(),
  }));
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const passar = (ms = 1) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

async function iniciar() {
  const hook = renderHook(() => useLiveEngine());
  await act(async () => {});
  act(() => hook.result.current.selecionarPrograma(hook.result.current.programasTodos[0]));
  await act(async () => { hook.result.current.iniciarPrograma(); });
  await passar(0);
  return hook;
}

async function tocarAte(posicao: number) {
  const player = players.find((p) => p.loadVideoById.mock.calls.length > 0)!;
  player.posicao = posicao;
  await passar(100);
  return player;
}

async function noAr() {
  const player = players.at(-1)!;
  await act(async () => { player.pronto(); });
  await act(async () => { player.tocando(); });
  await passar();
  return player;
}

it("num fade-out a voz entra no ponto de passagem e a faixa termina por baixo dela", async () => {
  mocks.proxima.mockResolvedValueOnce(musica("v1")).mockResolvedValueOnce(falado);
  await iniciar();
  const player = await noAr();

  await tocarAte(199);
  expect(audios.filter((s) => s.startsWith("blob:"))).toEqual([]);
  await tocarAte(200);
  await passar();

  expect(audios.filter((s) => s.startsWith("blob:"))).toHaveLength(1);
  expect(player.stopVideo).not.toHaveBeenCalled();
  await passar(2500);
  expect(player.stopVideo).toHaveBeenCalled();
  expect(eventos().slice(0, 3)).toEqual(["10:reproduzindo", "10:concluido", "11:reproduzindo"]);
});

it("entre duas músicas sai pouco depois do ponto e toca a assinatura", async () => {
  mocks.proxima.mockResolvedValueOnce(musica("v1"))
    .mockResolvedValueOnce(musica("v2", { bloco_id: 11, bloco_token: "t11" }));
  await iniciar();
  const player = await noAr();

  await tocarAte(200);
  expect(player.loadVideoById).toHaveBeenCalledTimes(1);
  await tocarAte(201.5);
  await passar();

  expect(player.loadVideoById).toHaveBeenCalledTimes(2);
  expect(audios).toContain("/audio/assinatura-passagem.mp3");
});

it("com outro player na transmissão espera a vez em vez de parar", async () => {
  recusas = [{ status: 409, message: "Outro player está transmitindo este programa" }];
  mocks.proxima.mockResolvedValueOnce(musica("v1"));
  const hook = await iniciar();
  expect(hook.result.current.programaAtivo).toBe(true);
  expect(hook.result.current.erro).toContain("Aguardando a vez");

  await passar(10_000);

  expect(eventos()).toEqual(["10:reproduzindo", "10:reproduzindo"]);
  expect(hook.result.current.erro).toBe("");
});

it("preparo expirado no servidor gera outro bloco", async () => {
  recusas = [{ status: 409, message: "Preparo expirado; gere um novo bloco" }];
  mocks.proxima.mockResolvedValueOnce(musica("v1"))
    .mockResolvedValue(musica("v2", { bloco_id: 11, bloco_token: "t11" }));
  const hook = await iniciar();
  await passar(100);

  expect(hook.result.current.programaAtivo).toBe(true);
  expect(eventos()).toContain("11:reproduzindo");
});

it("pausar durante a pausa antes do bloco registra a interrupção sem tocar nada", async () => {
  mocks.proxima.mockResolvedValueOnce(musica("v1", { pausa_antes_ms: 3000 }));
  const hook = await iniciar();
  await act(async () => { hook.result.current.pausarPrograma(); });
  await passar();

  expect(eventos()).toEqual(["10:reproduzindo", "10:interrompido"]);
  expect(players.every((p) => p.loadVideoById.mock.calls.length === 0)).toBe(true);
});

it("a cama de arquivo próprio toca sem player do YouTube e para junto com o programa", async () => {
  cama = { video_id: "", titulo: "Cama synthwave própria", arquivo: "/audio/cama-synthwave.mp3" };
  mocks.proxima.mockResolvedValueOnce(musica("v1"));
  const hook = await iniciar();
  await noAr();
  await tocarAte(200);
  await tocarAte(201.5);

  expect(audios).toContain("/audio/cama-synthwave.mp3");
  const registro = mocks.api.mock.calls.filter(([path]) => String(path).endsWith("/eventos"))
    .map(([, init]) => JSON.parse(String(init.body))).find((corpo) => corpo.estado === "concluido");
  expect(registro.cama).toBe("Cama synthwave própria");
  expect(registro.tentativas[0]).toMatchObject({ tipo_final: "fade", fim_planejado_s: 200 });
  expect(players.flatMap((p) => p.loadVideoById.mock.calls)).toHaveLength(1);
  await act(async () => { hook.result.current.pausarPrograma(); });
});
