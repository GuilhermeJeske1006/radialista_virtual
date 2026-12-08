import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import VinhetagemPage from "../../app/vinhetagem/page";
import { PROGRAMA_VAZIO } from "../../lib/types";

const apiFetchMock = vi.fn();
const apiFetchFormMock = vi.fn();

vi.mock("../../components/AppShell", () => ({
  default: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));

vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return {
    ...actual,
    apiFetch: (...args: unknown[]) => apiFetchMock(...args),
    apiFetchForm: (...args: unknown[]) => apiFetchFormMock(...args),
    apiFetchBlob: vi.fn(),
  };
});

const categoriasFixture = [
  { id: 1, nome: "Efeitos Sonoros", tipo: "biblioteca" as const },
  { id: 2, nome: "Comerciais", tipo: "propaganda" as const },
];

function mockCarregamentoInicial() {
  apiFetchMock.mockImplementation((path: string) => {
    if (path === "/categorias-vinheta") return Promise.resolve(categoriasFixture);
    if (path === "/biblioteca-audio") return Promise.resolve([]);
    if (path === "/patrocinadores") return Promise.resolve([]);
    if (path === "/config/radialistas") return Promise.resolve([]);
    if (path === "/config/programas") {
      return Promise.resolve([
        {
          ...PROGRAMA_VAZIO,
          id: 10,
          radio_config_id: 1,
          nome: "Jornal da Manhã",
          horario_inicio: "07:00:00",
          horario_fim: "09:00:00",
        },
      ]);
    }
    return Promise.resolve([]);
  });
}

describe("VinhetagemPage - arraste em lote e inserção na programação", () => {
  beforeEach(() => {
    apiFetchMock.mockReset();
    apiFetchFormMock.mockReset();
    mockCarregamentoInicial();
  });

  it("arrastar vários áudios sobre categoria de biblioteca envia lote para /biblioteca-audio e oferece inserir na programação", async () => {
    apiFetchFormMock.mockResolvedValueOnce([
      { id: 11, nome: "aplausos", categoria_id: 1, audio_nome_original: "aplausos.mp3", duracao_segundos: 3, cor: null, ordem: 0, ativo: true },
      { id: 12, nome: "risada", categoria_id: 1, audio_nome_original: "risada.wav", duracao_segundos: 2, cor: null, ordem: 0, ativo: true },
    ]);

    render(<VinhetagemPage />);
    const cardBiblioteca = await screen.findByTestId("categoria-card-1");

    const f1 = new File(["audio1"], "aplausos.mp3", { type: "audio/mpeg" });
    const f2 = new File(["audio2"], "risada.wav", { type: "audio/wav" });
    const invalido = new File(["texto"], "notas.txt", { type: "text/plain" });

    fireEvent.drop(cardBiblioteca, {
      dataTransfer: { files: [f1, f2, invalido], types: ["Files"] },
    });

    await waitFor(() => {
      expect(apiFetchFormMock).toHaveBeenCalledWith(
        "/biblioteca-audio",
        expect.any(FormData),
        "POST"
      );
    });

    const formData = apiFetchFormMock.mock.calls[0][1] as FormData;
    expect(formData.get("categoria_id")).toBe("1");
    expect((formData.getAll("arquivos") as File[]).map((f) => f.name)).toEqual(["aplausos.mp3", "risada.wav"]);

    expect(await screen.findByText(/2 áudios importados em "Efeitos Sonoros"/)).toBeInTheDocument();
    expect(screen.getByText(/Ignorados: notas\.txt/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Inserir na programação…" }));
    expect(await screen.findByText("Inserir na programação existente")).toBeInTheDocument();
    expect(await screen.findByText("Jornal da Manhã")).toBeInTheDocument();
  });

  it("arrastar vários comerciais sobre categoria de propaganda envia lote para /patrocinadores/lote", async () => {
    apiFetchFormMock.mockResolvedValueOnce([
      { id: 21, nome: "Spot Padaria", categoria_id: 2, tipo_conteudo: "audio", texto: null, audio_nome_original: "Spot Padaria.mp3", duracao_segundos: 15, voz_id: null, ativo: true },
      { id: 22, nome: "Spot Farmacia", categoria_id: 2, tipo_conteudo: "audio", texto: null, audio_nome_original: "Spot Farmacia.mp3", duracao_segundos: 20, voz_id: null, ativo: true },
    ]);

    render(<VinhetagemPage />);
    const cardComerciais = await screen.findByTestId("categoria-card-2");

    const c1 = new File(["c1"], "Spot Padaria.mp3", { type: "audio/mpeg" });
    const c2 = new File(["c2"], "Spot Farmacia.mp3", { type: "audio/mpeg" });

    fireEvent.drop(cardComerciais, {
      dataTransfer: { files: [c1, c2], types: ["Files"] },
    });

    await waitFor(() => {
      expect(apiFetchFormMock).toHaveBeenCalledWith(
        "/patrocinadores/lote",
        expect.any(FormData),
        "POST"
      );
    });

    const formData = apiFetchFormMock.mock.calls[0][1] as FormData;
    expect(formData.get("categoria_id")).toBe("2");
    expect((formData.getAll("arquivos") as File[]).map((f) => f.name)).toEqual(["Spot Padaria.mp3", "Spot Farmacia.mp3"]);
    expect(await screen.findByText(/2 áudios importados em "Comerciais"/)).toBeInTheDocument();
  });
});
