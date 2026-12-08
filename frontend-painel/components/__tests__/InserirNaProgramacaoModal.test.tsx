import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import InserirNaProgramacaoModal from "../InserirNaProgramacaoModal";
import { PROGRAMA_VAZIO } from "../../lib/types";

const apiFetchMock = vi.fn();

vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return { ...actual, apiFetch: (...args: unknown[]) => apiFetchMock(...args) };
});

const programasFixture = [
  {
    ...PROGRAMA_VAZIO,
    id: 1,
    radio_config_id: 1,
    nome: "Manhã Show",
    horario_inicio: "08:00:00",
    horario_fim: "12:00:00",
  },
  {
    ...PROGRAMA_VAZIO,
    id: 2,
    radio_config_id: 1,
    nome: "Tarde Livre",
    horario_inicio: "14:00:00",
    horario_fim: "18:00:00",
  },
];

describe("InserirNaProgramacaoModal", () => {
  beforeEach(() => {
    apiFetchMock.mockReset();
  });

  it("usa modo por_blocos como padrão, mostra prévia e envia para /config/programas/inserir-blocos", async () => {
    apiFetchMock.mockImplementation((path: string, options?: RequestInit) => {
      if (path === "/config/programas") return Promise.resolve(programasFixture);
      if (path === "/config/programas/inserir-blocos") {
        const body = JSON.parse(String(options?.body ?? "{}"));
        return Promise.resolve([
          {
            programa_id: 1,
            nome: "Manhã Show",
            usa_relogio: false,
            adicionados: body.blocos,
            ignorados: [],
            estrutura_blocos: ["abertura", "musica", "vinheta:passagem", "musica"],
            pool_totais: { passagem: 2 },
            blocos_resumo: [
              { tipo: "abertura", rotulo: "Abertura", itens: ["abertura"], vinhetas_count: 0 },
              { tipo: "bloco", rotulo: "Bloco 1", itens: ["musica", "vinheta:passagem", "musica"], vinhetas_count: 1 },
            ],
            avisos: ["Passagem: 2 vinhetas em rotação distribuídas em 1 bloco(s) (máximo 1 vinheta por bloco)."],
          },
        ]);
      }
      return Promise.resolve([]);
    });

    const onClose = vi.fn();
    const onConcluido = vi.fn();

    render(
      <InserirNaProgramacaoModal
        open={true}
        onClose={onClose}
        itens={[
          { bloco: "vinheta:10", nome: "Vinheta 1", tipo: "biblioteca", papel: "passagem" },
          { bloco: "vinheta:11", nome: "Vinheta 2", tipo: "biblioteca", papel: "passagem" },
        ]}
        onConcluido={onConcluido}
      />
    );

    await screen.findByText("Manhã Show");
    await userEvent.click(screen.getByLabelText(/Manhã Show/));

    expect(await screen.findByTestId("previa-por-blocos")).toBeInTheDocument();
    expect(await screen.findByText(/Bloco 1 \(3 · 1 vinheta\)/)).toBeInTheDocument();
    expect(screen.getByText("Passagem: 2")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Inserir em 1 programa" }));

    await waitFor(() => {
      expect(apiFetchMock).toHaveBeenCalledWith(
        "/config/programas/inserir-blocos",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({
            programa_ids: [1],
            blocos: ["vinheta:10", "vinheta:11"],
            modo: "por_blocos",
            evitar_duplicados: true,
          }),
        })
      );
    });
    expect(onConcluido).toHaveBeenCalledWith("2 bloco(s) inserido(s) em 1 programa(s).");
    expect(onClose).toHaveBeenCalled();
  });

  it("permite escolher modo fim e envia para /config/programas/inserir-blocos", async () => {
    apiFetchMock.mockImplementation((path: string) => {
      if (path === "/config/programas") return Promise.resolve(programasFixture);
      return Promise.resolve([
        { programa_id: 1, nome: "Manhã Show", adicionados: ["patrocinador:5", "patrocinador:6"], ignorados: [], estrutura_blocos: [] },
        { programa_id: 2, nome: "Tarde Livre", adicionados: ["patrocinador:5", "patrocinador:6"], ignorados: [], estrutura_blocos: [] },
      ]);
    });

    const onClose = vi.fn();
    const onConcluido = vi.fn();

    render(
      <InserirNaProgramacaoModal
        open={true}
        onClose={onClose}
        itens={[
          { bloco: "patrocinador:5", nome: "Padaria Central", tipo: "propaganda" },
          { bloco: "patrocinador:6", nome: "Auto Peças", tipo: "propaganda" },
        ]}
        onConcluido={onConcluido}
      />
    );

    await screen.findByText("Manhã Show");
    await userEvent.click(screen.getByRole("button", { name: "Selecionar todos" }));
    await userEvent.click(screen.getByLabelText(/Adicionar no fim/));
    await userEvent.click(screen.getByRole("button", { name: "Inserir em 2 programas" }));

    await waitFor(() => {
      expect(apiFetchMock).toHaveBeenCalledWith(
        "/config/programas/inserir-blocos",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({
            programa_ids: [1, 2],
            blocos: ["patrocinador:5", "patrocinador:6"],
            modo: "fim",
            evitar_duplicados: true,
          }),
        })
      );
    });
    expect(onConcluido).toHaveBeenCalledWith("4 bloco(s) inserido(s) em 2 programa(s).");
    expect(onClose).toHaveBeenCalled();
  });
});
