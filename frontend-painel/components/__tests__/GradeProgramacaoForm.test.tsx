import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import GradeProgramacaoForm from "../GradeProgramacaoForm";
import { PROGRAMA_VAZIO, Programa } from "../../lib/types";
import { BibliotecaAudioItem } from "../../lib/bibliotecaAudio";

function programaFixture(overrides: Partial<Programa> = {}): Programa {
  return {
    ...PROGRAMA_VAZIO,
    id: 5,
    radio_config_id: 1,
    horario_inicio: "08:00:00",
    horario_fim: "10:00:00",
    ...overrides,
  };
}

const apiFetchMock = vi.fn();

vi.mock("../../lib/api", () => ({
  apiFetch: (...args: unknown[]) => apiFetchMock(...args),
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.status = status;
    }
  },
}));

type MockDados = {
  programa: Programa;
  patrocinadores?: unknown[];
  vinhetas?: BibliotecaAudioItem[];
  categorias?: unknown[];
  roster?: unknown[];
  radialistas?: unknown[];
};

async function renderComPrograma({
  programa,
  patrocinadores = [],
  vinhetas = [],
  categorias = [],
  roster = [],
  radialistas = [],
}: MockDados) {
  apiFetchMock.mockImplementation((path: string) => {
    if (path === "/patrocinadores") return Promise.resolve(patrocinadores);
    if (path === "/biblioteca-audio") return Promise.resolve(vinhetas);
    if (path === "/categorias-vinheta") return Promise.resolve(categorias);
    if (path === "/config/radialistas") return Promise.resolve(radialistas);
    if (path === `/config/programas/${programa.id}/radialistas`) return Promise.resolve(roster);
    if (path === `/config/programas/${programa.id}`) return Promise.resolve(programa);
    return Promise.resolve(programa);
  });
  render(<GradeProgramacaoForm programaId={programa.id} />);
  await screen.findByText(/Roteiro do programa/);
}

describe("GradeProgramacaoForm", () => {
  it("carrega o programa e mostra a estrutura salva", async () => {
    await renderComPrograma({ programa: programaFixture({ estrutura_blocos: ["abertura", "musica"] }) });
    expect(await screen.findByText("Abertura")).toBeInTheDocument();
    expect(screen.getAllByText("Música").length).toBeGreaterThan(0);
  });

  it("mostra erro quando o programa nao carrega", async () => {
    apiFetchMock.mockImplementation((path: string) => {
      if (path === `/config/programas/5`) return Promise.reject(new Error("Erro ao carregar programa"));
      return Promise.resolve([]);
    });
    render(<GradeProgramacaoForm programaId={5} />);
    expect(await screen.findByText("Erro ao carregar programa")).toBeInTheDocument();
  });

  it("salva a programação chamando PUT com a estrutura atual", async () => {
    await renderComPrograma({ programa: programaFixture({ estrutura_blocos: ["abertura"] }) });
    apiFetchMock.mockClear();
    // Mantém as respostas por rota: o elenco ainda pode estar carregando.

    await userEvent.click(screen.getByRole("button", { name: "Salvar programação" }));

    expect(apiFetchMock).toHaveBeenCalledWith(
      "/config/programas/5",
      expect.objectContaining({ method: "PUT" })
    );
    expect(await screen.findByText("Programação salva.")).toBeInTheDocument();
  });

  it("mostra a secao de elenco do programa", async () => {
    await renderComPrograma({ programa: programaFixture({ estrutura_blocos: [] }) });
    expect(screen.getByText("Elenco do programa")).toBeInTheDocument();
  });

  it("reorganiza a programação por blocos chamando POST /reorganizar-blocos", async () => {
    await renderComPrograma({
      programa: programaFixture({ estrutura_blocos: ["abertura", "vinheta:1", "vinheta:2", "musica"] }),
    });
    apiFetchMock.mockResolvedValueOnce({
      programa_id: 5,
      nome: "Teste",
      adicionados: ["vinheta:1", "vinheta:2"],
      ignorados: [],
      estrutura_blocos: ["abertura", "musica", "vinheta:passagem"],
      avisos: ["Passagem: 2 vinhetas em rotação distribuídas em 1 bloco(s) (máximo 1 vinheta por bloco)."],
    });

    await userEvent.click(screen.getByRole("button", { name: "Reorganizar por blocos" }));

    expect(apiFetchMock).toHaveBeenCalledWith(
      "/config/programas/5/reorganizar-blocos",
      expect.objectContaining({ method: "POST" })
    );
    expect(await screen.findByText(/Programação reorganizada por blocos/)).toBeInTheDocument();
    expect(screen.getByText("Vinheta: Passagem (rotação)")).toBeInTheDocument();
  });
});
