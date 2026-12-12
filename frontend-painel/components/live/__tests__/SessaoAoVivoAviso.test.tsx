import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import SessaoAoVivoAviso from "../SessaoAoVivoAviso";
import { protegerSessaoAoVivo, sessaoAoVivoPendente, tratarSessaoRecusada } from "../../../lib/sessaoAoVivo";

const mocks = vi.hoisted(() => ({ api: vi.fn(), sinal: vi.fn() }));
vi.mock("../../../lib/api", () => ({ apiFetch: mocks.api, apiFetchComTimeout: mocks.api, ApiError: class extends Error {} }));
vi.mock("../../../lib/useConta", () => ({ useConta: () => ({ id: 3, email: "radio@teste.com" }) }));
vi.mock("../../../lib/blocosReproduzidos", () => ({ sinalDoPlayer: mocks.sinal }));
let liberar: () => void;

beforeEach(() => {
  vi.useFakeTimers();
  vi.resetAllMocks();
  mocks.api.mockResolvedValue({});
  mocks.sinal.mockReturnValue(null);
  liberar = protegerSessaoAoVivo();
});
afterEach(() => { cleanup(); liberar(); vi.useRealTimers(); });

it("senha errada mantém reconexão na mesma tela; mesma conta recupera a sessão e limpa a senha", async () => {
  render(<SessaoAoVivoAviso ativa />);
  act(() => tratarSessaoRecusada());
  mocks.api.mockImplementation((path: string) => {
    if (path === "/auth/login") return Promise.reject(new Error("Senha inválida"));
    return Promise.resolve({});
  });
  fireEvent.change(screen.getByLabelText("Senha"), { target: { value: "errada" } });
  await act(async () => { fireEvent.submit(screen.getByRole("button", { name: "Reconectar sessão" }).closest("form")!); });
  expect(screen.getByText("Senha inválida")).toBeInTheDocument();
  expect(screen.getByLabelText("Senha")).toHaveValue("");
  expect(sessaoAoVivoPendente()).toBe(true);
  mocks.api.mockImplementation((path: string) => Promise.resolve(path === "/auth/login" ? { papel: "usuario" } : { id: 3 }));
  fireEvent.change(screen.getByLabelText("Senha"), { target: { value: "correta" } });
  await act(async () => { fireEvent.submit(screen.getByRole("button", { name: "Reconectar sessão" }).closest("form")!); });
  expect(sessaoAoVivoPendente()).toBe(false);
  expect(screen.queryByLabelText("Senha")).not.toBeInTheDocument();
});

it("não recupera a transmissão com outra conta", async () => {
  render(<SessaoAoVivoAviso ativa />);
  act(() => tratarSessaoRecusada());
  mocks.api.mockImplementation((path: string) => Promise.resolve(path === "/auth/login" ? { papel: "usuario" } : { id: 9 }));
  fireEvent.change(screen.getByLabelText("Senha"), { target: { value: "correta" } });
  await act(async () => { fireEvent.submit(screen.getByRole("button", { name: "Reconectar sessão" }).closest("form")!); });
  expect(sessaoAoVivoPendente()).toBe(true);
  expect(screen.getByText("Use a mesma conta que iniciou esta transmissão.")).toBeInTheDocument();
});

it("avisa antes de um minuto sem confirmação e remove o aviso quando o sinal volta", async () => {
  mocks.sinal.mockReturnValue({ primeiroEnvio: Date.now(), confirmadoEm: Date.now(), erro: null });
  render(<SessaoAoVivoAviso ativa />);
  await act(async () => { await vi.advanceTimersByTimeAsync(50_000); });
  expect(screen.getByRole("alert")).toHaveTextContent("mais de 45 segundos");
  mocks.sinal.mockReturnValue({ primeiroEnvio: Date.now(), confirmadoEm: Date.now(), erro: null });
  await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});
