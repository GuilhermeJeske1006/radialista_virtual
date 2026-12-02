import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useLiveEngine } from "../useLiveEngine";
import { PROGRAMA_VAZIO } from "../../lib/types";

// Plano do Flashback, itens 1 e 3: o player relata cada tentativa de faixa, um retorno atrasado da faixa anterior
// não conclui a seguinte, o preparo descartado é avisado ao servidor e o histórico diz o que não tocou.

const mocks = vi.hoisted(() => ({ api: vi.fn(), proxima: vi.fn(), tts: vi.fn(), arquivo: vi.fn() }));
vi.mock("../../lib/api", () => ({
  apiFetch: mocks.api, apiFetchComTimeout: mocks.proxima,
  apiFetchBlob: mocks.arquivo, apiFetchBlobComTimeout: mocks.tts,
  ApiError: class extends Error {},
}));
vi.mock("../../lib/radialistas", () => ({ setRadialistaAtualId: vi.fn() }));

type Eventos = {
  onStateChange: (e: { data: number; target: MusicaTeste }) => void;
  onError: (e: { data: number }) => void;
  onReady: (e: { target: MusicaTeste }) => void;
};
const musicas: MusicaTeste[] = [];
class MusicaTeste {
  constructor(_id: string, public config: { events: Eventos }) { musicas.push(this); }
  loadVideoById = vi.fn();
  stopVideo() {}
  destroy() {}
  mute() {}
  unMute() {}
  setVolume() {}
  playVideo() {}
  getVolume() { return 0; }
  pronto() { this.config.events.onReady({ target: this }); }
  tocando() { this.config.events.onStateChange({ data: 1, target: this }); }
  fim() { this.config.events.onStateChange({ data: 0, target: this }); }
  falhar(codigo: number) { this.config.events.onError({ data: codigo }); }
}

class AudioTeste {
  onended: (() => void) | null = null;
  volume = 0;
  ended = false;
  addEventListener() {}
  play = vi.fn(() => Promise.resolve());
  pause() {}
}

const musica = (video: string, titulo: string, extra = {}) => ({
  tipo: "musica", fala: "", video_id: video, titulo_musica: titulo, criado_em: new Date().toISOString(),
  audio_status: "nao_aplicavel", pausa_antes_ms: 0, bloco_id: 10, bloco_token: "t10", bloco_programa_id: 1, ...extra,
});

const chamadas = (trecho: string) => mocks.api.mock.calls
  .filter(([path]) => String(path).includes(trecho))
  .map(([path, init]) => [String(path), init?.body ? JSON.parse(String(init.body)) : null] as const);

beforeEach(() => {
  vi.useFakeTimers();
  vi.resetAllMocks();
  musicas.length = 0;
  mocks.api.mockImplementation((path: string) => {
    if (path === "/config/radialistas") return Promise.resolve([{ id: 1, nome_locutor: "Ana", timezone: "UTC" }]);
    if (path === "/config/radialistas/1/programas") return Promise.resolve([
      { ...PROGRAMA_VAZIO, id: 1, radio_config_id: 1, ativo: false },
    ]);
    if (path === "/config/radio") return Promise.resolve({});
    if (path.endsWith("/preparo")) return Promise.resolve({ disponivel: false });
    if (path.includes("/ouvintes/transmissao/")) return Promise.resolve({ estado: "ok" });
    return Promise.reject(new Error("Sem cama musical neste teste"));
  });
  mocks.proxima.mockImplementation(() => new Promise(() => {}));
  mocks.tts.mockImplementation(() => new Promise(() => {}));
  vi.stubGlobal("Audio", AudioTeste);
  vi.stubGlobal("YT", { Player: MusicaTeste, PlayerState: { ENDED: 0, PLAYING: 1 } });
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

async function iniciar() {
  const hook = renderHook(() => useLiveEngine());
  await act(async () => {});
  act(() => hook.result.current.selecionarPrograma(hook.result.current.programasTodos[0]));
  await act(async () => { hook.result.current.iniciarPrograma(); });
  await act(async () => { await vi.advanceTimersByTimeAsync(0); });
  return hook;
}

const passar = (ms = 1) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

it("fim que chega antes de a faixa começar é ignorado", async () => {
  mocks.proxima.mockResolvedValueOnce(musica("v1", "One"));
  await iniciar();
  await act(async () => { musicas[0].pronto(); });

  await act(async () => { musicas[0].fim(); });
  await passar();
  expect(chamadas("/eventos").map(([, corpo]) => corpo.estado)).toEqual(["reproduzindo"]);

  await act(async () => { musicas[0].tocando(); });
  await act(async () => { musicas[0].fim(); });
  await passar();
  const final = chamadas("/eventos").at(-1)![1];
  expect(final.tentativas).toMatchObject([{ video_id: "v1", resultado: "concluida", iniciou: true, substituta: false }]);
});

it("relata a falha e a substituta como tentativas separadas e descarta o que estava preparado", async () => {
  mocks.proxima
    .mockResolvedValueOnce(musica("v1", "Heaven Is a Place on Earth", { fala: "" }))
    .mockResolvedValueOnce(musica("v2", "Africa", { bloco_id: 11, bloco_token: "t11" }));
  const base = mocks.api.getMockImplementation()!;
  mocks.api.mockImplementation((path: string, init?: unknown) => path.endsWith("/musica-substituta")
    ? Promise.resolve({ video_id: "v9", titulo: "Rosanna" }) : base(path, init));
  await iniciar();
  await act(async () => { musicas[0].pronto(); });

  await act(async () => { musicas[0].falhar(150); });
  await passar();
  expect(chamadas("/blocos/11/cancelar")).toEqual([["/ouvintes/transmissao/blocos/11/cancelar", { token: "t11" }]]);

  await act(async () => { musicas[0].tocando(); });
  await act(async () => { musicas[0].fim(); });
  await passar();
  const final = chamadas("/blocos/10/eventos").at(-1)![1];
  expect(final.tentativas).toMatchObject([
    { video_id: "v1", resultado: "falhou", iniciou: false, motivo: "erro_150", substituta: false },
    { video_id: "v9", resultado: "concluida", iniciou: true, substituta: true },
  ]);
});

it("o histórico enviado depois diz qual faixa anunciada não tocou", async () => {
  mocks.proxima.mockResolvedValueOnce(musica("v1", "Heaven Is a Place on Earth", { fala: "Agora, Belinda Carlisle." }));
  mocks.tts.mockResolvedValueOnce(new Blob(["voz"]));
  const audios: AudioTeste[] = [];
  vi.stubGlobal("Audio", class extends AudioTeste {
    constructor(src: string) { super(); if (!src.startsWith("data:")) audios.push(this); }
  });
  await iniciar();
  await act(async () => { audios[0].onended?.(); });
  await passar();
  await act(async () => { musicas[0].pronto(); });
  mocks.proxima.mockClear();
  await act(async () => { musicas[0].falhar(100); });
  await passar(1000);

  const pedido = mocks.proxima.mock.calls.find(([path]) => String(path).endsWith("/proxima"));
  expect(JSON.parse(pedido![1].body).historico.at(-1))
    .toBe("musica: Agora, Belinda Carlisle. [Anunciada e não tocou: Heaven Is a Place on Earth]");
});

it("pausar cancela no servidor o bloco já preparado", async () => {
  mocks.proxima
    .mockResolvedValueOnce(musica("v1", "One"))
    .mockResolvedValueOnce(musica("v2", "Africa", { bloco_id: 11, bloco_token: "t11" }));
  const hook = await iniciar();

  await act(async () => { hook.result.current.pausarPrograma(); });
  await passar();

  expect(chamadas("/cancelar").map(([path]) => path)).toContain("/ouvintes/transmissao/blocos/11/cancelar");
  expect(chamadas("/blocos/10/cancelar")).toEqual([]);
});
