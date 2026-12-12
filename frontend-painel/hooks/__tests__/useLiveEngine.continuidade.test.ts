import { act, renderHook, cleanup } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useLiveEngine } from "../useLiveEngine";
import { PROGRAMA_VAZIO } from "../../lib/types";
import { ApiError } from "../../lib/api";

const mocks = vi.hoisted(() => ({ api: vi.fn(), proxima: vi.fn(), tts: vi.fn(), audio: vi.fn() }));
vi.mock("../../lib/api", () => ({
  apiFetch: mocks.api,
  apiFetchComTimeout: mocks.proxima,
  apiFetchBlob: mocks.tts,
  apiFetchBlobComTimeout: mocks.tts,
  ApiError: class extends Error {
    constructor(public status: number, message: string) { super(message); }
  },
}));
vi.mock("../../lib/radialistas", () => ({ setRadialistaAtualId: vi.fn() }));

beforeEach(() => {
  vi.useFakeTimers();
  vi.clearAllMocks();
  mocks.api.mockImplementation((path: string) => {
    if (path === "/config/radialistas") return Promise.resolve([{ id: 1, nome_locutor: "Ana", timezone: "UTC" }]);
    if (path === "/config/radialistas/1/programas") return Promise.resolve([
      { ...PROGRAMA_VAZIO, id: 1, radio_config_id: 1, ativo: false, perfil_programacao: "musical_companhia" },
    ]);
    if (path === "/config/radio") return Promise.resolve({});
    return Promise.reject(new Error("Sem cama musical neste teste"));
  });
  // sondagem de autoplay (silencio em data:) nao conta como fala tocada
  vi.stubGlobal("Audio", class {
    constructor(src = "") { if (!src.startsWith("data:")) mocks.audio(); }
    play() { return Promise.reject(new Error("sem autoplay no teste")); }
  });
  vi.stubGlobal("YT", { Player: class {} });
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:teste"), revokeObjectURL: vi.fn() }));
  mocks.proxima.mockImplementation(() => new Promise(() => {}));
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

async function iniciar(resposta: Record<string, unknown>) {
  mocks.proxima.mockResolvedValueOnce({ criado_em: new Date().toISOString(), ...resposta });
  const hook = renderHook(() => useLiveEngine());
  await act(async () => {});
  act(() => hook.result.current.selecionarPrograma(hook.result.current.programasTodos[0]));
  await act(async () => { hook.result.current.iniciarPrograma(); });
  return hook;
}

it("música sem locução não solicita TTS e a pausa pode ser cancelada", async () => {
  const { result } = await iniciar({ tipo: "musica", fala: "", video_id: "faixa123", audio_status: "nao_aplicavel", pausa_antes_ms: 800 });
  expect(result.current.totalFalas).toBe(1);
  expect(mocks.tts).not.toHaveBeenCalled();
  act(() => result.current.pausarPrograma());
  await act(async () => { await vi.advanceTimersByTimeAsync(1500); });
  expect(mocks.audio).not.toHaveBeenCalled();
  expect(result.current.programaAtivo).toBe(false);
});

it("pausar durante a espera impede que uma fala pronta comece depois", async () => {
  const { result } = await iniciar({ tipo: "retomada", fala: "Boa companhia!", audio_status: "pronto", audio_base64: btoa("mp3"), pausa_antes_ms: 800 });
  expect(result.current.totalFalas).toBe(1);
  await act(async () => { await vi.advanceTimersByTimeAsync(300); });
  act(() => result.current.pausarPrograma());
  await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
  expect(mocks.audio).not.toHaveBeenCalled();
  expect(mocks.tts).not.toHaveBeenCalled();
});

it.each(["ReadTimeout", "orcamento_ia_esgotado"])("não repete síntese já tentada pelo backend: %s", async (audioErro) => {
  const { result } = await iniciar({ tipo: "comentario", fala: "Boa companhia!", audio_status: "falhou", audio_erro: audioErro });
  expect(mocks.tts).not.toHaveBeenCalled();
  expect(result.current.programaAtivo).toBe(true);
  await act(async () => { result.current.pausarPrograma(); });
});

it("não cobra novamente uma linha multivoz que o backend já tentou preparar", async () => {
  const { result } = await iniciar({
    tipo: "comentario", fala: "Bom dia!", audio_status: "nao_aplicavel",
    falas: [{ radialista_id: 1, nome_locutor: "Ana", voz_id: "voz", texto: "Bom dia!" }],
    audios_falas_base64: [null],
  });
  expect(mocks.tts).not.toHaveBeenCalled();
  await act(async () => { result.current.pausarPrograma(); });
});

it("outro player ativo interrompe a tentativa sem gerar TTS de contingência", async () => {
  mocks.proxima.mockRejectedValueOnce(new ApiError(409, "Outro player está transmitindo este programa"));
  const hook = renderHook(() => useLiveEngine());
  await act(async () => {});
  act(() => hook.result.current.selecionarPrograma(hook.result.current.programasTodos[0]));
  await act(async () => { hook.result.current.iniciarPrograma(); });
  expect(hook.result.current.programaAtivo).toBe(false);
  expect(mocks.tts).not.toHaveBeenCalled();
  expect(mocks.proxima).toHaveBeenCalledTimes(1);
});
