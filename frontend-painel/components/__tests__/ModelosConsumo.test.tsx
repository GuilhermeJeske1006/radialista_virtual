import { beforeEach, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import ModelosConsumo from "../ModelosConsumo";

const api = vi.hoisted(() => vi.fn());
vi.mock("../../lib/api", () => ({ apiFetch: api }));

const plano = {
  id: "locufy", nome: "Locufy", descricao: "", limitacoes: "-", recomendada: true,
  modelo_texto: "claude-sonnet-5-5", modelo_voz: "eleven_v4", preco_hora_brl: 6,
  por_perfil: [
    { id: "musical", nome: "Musical", descricao: "", minutos_fala_por_hora: 8, preco_hora_brl: 6 },
    { id: "variedades", nome: "Variedades", descricao: "", minutos_fala_por_hora: 18, preco_hora_brl: 13 },
  ],
};
const catalogo = { mensalidade_brl: 69.9, minutos_fala_por_hora: 8, premissas: "",
  padrao: { texto: "claude-sonnet-5-5", voz: "eleven_v4" }, combinacoes: [plano] };
const programa = (id: number, nome: string) =>
  ({ id, nome, radio_config_id: 1, horario_inicio: "06:00:00", horario_fim: "09:00:00", dias_semana: [], data_especifica: null });

beforeEach(() => {
  api.mockReset();
  api.mockImplementation((path: string) => {
    if (path === "/config/programas") return Promise.resolve([programa(9, "Manhã"), programa(10, "Tarde")]);
    if (path === "/billing/combinacoes") return Promise.resolve(catalogo);
    return Promise.reject(new Error("inesperado " + path));
  });
});

const linha = async (nome: string) => (await screen.findByText(nome, { selector: "p" })).closest("li")!;

it("mostra o mesmo locutor em todos os programas e nenhuma opção de troca", async () => {
  render(<ModelosConsumo />);
  const manha = await linha("Manhã");
  expect(within(manha).getByText("Locufy")).toBeInTheDocument();
  expect(within(manha).getByText("Claude Sonnet 5.5")).toHaveAttribute("translate", "no");
  expect(within(manha).getByText("ElevenLabs v4")).toBeInTheDocument();
  // 3 h × 30 exibições × R$ 6/h
  expect(within(manha).getByText(/≈ R\$\s540,00\/mês de uso em um programa musical/)).toBeInTheDocument();
  expect(within(await linha("Atendimento WhatsApp")).getAllByText("Claude Sonnet 5.5").length).toBeGreaterThan(0);
  expect(screen.queryByRole("button", { name: /Trocar modelo/ })).not.toBeInTheDocument();
  expect(screen.queryByText(/Troque quando quiser/)).not.toBeInTheDocument();
});

it("mostra o preço por hora de cada tipo de programa", async () => {
  render(<ModelosConsumo />);
  await linha("Manhã");
  expect(screen.getByText(/Musical: ≈ R\$\s6,00 por hora \(8 min de fala\)/)).toBeInTheDocument();
  expect(screen.getByText(/Variedades: ≈ R\$\s13,00 por hora \(18 min de fala\)/)).toBeInTheDocument();
});

it("sem programas orienta a criar um", async () => {
  api.mockImplementation((path: string) => path === "/config/programas" ? Promise.resolve([]) : Promise.resolve(catalogo));
  render(<ModelosConsumo />);
  expect(await screen.findByText(/Crie um programa em/)).toBeInTheDocument();
});

it("falha ao carregar avisa", async () => {
  api.mockRejectedValue(new Error("x"));
  render(<ModelosConsumo />);
  expect(await screen.findByRole("alert")).toHaveTextContent(/Não foi possível carregar os programas/);
});
