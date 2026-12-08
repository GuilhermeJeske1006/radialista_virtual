import { beforeEach, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import CombinacaoSelect from "../CombinacaoSelect";

const api = vi.hoisted(() => vi.fn());
vi.mock("../../lib/api", () => ({ apiFetch: api }));

const plano = {
  id: "locufy",
  nome: "Locufy",
  descricao: "Locução de rádio com pique, contexto e voz natural.",
  limitacoes: "Não aceita ajuste de velocidade da fala.",
  recomendada: true,
  modelo_texto: "claude-sonnet-5-5",
  modelo_voz: "eleven_v4",
  preco_hora_brl: 4.2,
  custo_hora_brl: { texto: 1.49, classificacao: 0.26, voz: 2.45 },
  preco_mes_referencia_brl: 126,
  preco_mil_caracteres_brl: 1.1,
  por_perfil: [
    { id: "musical_enxuto", nome: "Musical enxuto", descricao: "", minutos_fala_por_hora: 1.7, preco_hora_brl: 3.66 },
    { id: "variedades", nome: "Variedades e conversa", descricao: "", minutos_fala_por_hora: 18.8, preco_hora_brl: 22.45 },
  ],
};

const catalogo = {
  minutos_fala_por_hora: 6.5,
  horas_mes_referencia: 30,
  premissas: "Estimativa para um programa musical com locutor.",
  combinacoes: [plano],
};

beforeEach(() => {
  api.mockReset();
  api.mockResolvedValue(catalogo);
});

it("mostra o plano único, modelos padronizados e composição do custo sem seleção de modelo", async () => {
  const onChange = vi.fn();
  render(<CombinacaoSelect value={null} onChange={onChange} />);
  expect(await screen.findByText(/Locutor Locufy/)).toBeInTheDocument();
  expect(screen.getAllByText("Claude Sonnet 5.5")[0]).toHaveAttribute("translate", "no");
  expect(screen.getAllByText("ElevenLabs v4")[0]).toBeInTheDocument();
  expect(screen.getByText(/4,20 \/ hora de programa/)).toBeInTheDocument();
  expect(screen.getByText(/1 h por dia: ≈ R\$\s126,00\/mês de uso \(30 h no mês\)/)).toBeInTheDocument();
  expect(screen.getByText(/Musical enxuto: ≈ R\$\s3,66 por hora/)).toBeInTheDocument();
  expect(screen.getByText(/Variedades e conversa: ≈ R\$\s22,45 por hora/)).toBeInTheDocument();
  expect(screen.getByText(/Você paga só pelo uso, sem mensalidade/)).toBeInTheDocument();
  expect(screen.queryByRole("radio")).not.toBeInTheDocument();
  await userEvent.click(screen.getByText("Ver composição do custo"));
  expect(screen.getByText(/R\$\s2,45\/h/)).toBeVisible();
  expect(screen.getByText(/1,10 por mil caracteres/)).toBeInTheDocument();
  await waitFor(() => expect(onChange).toHaveBeenCalledWith(plano));
});

it("estima o mês do programa pelo horário", async () => {
  const programa = { horario_inicio: "06:00:00", horario_fim: "09:00:00", dias_semana: [], data_especifica: null };
  render(<CombinacaoSelect value={null} onChange={vi.fn()} programa={programa} />);
  // 3 h × 30 exibições × R$ 4,20/h = R$ 378,00
  expect(await screen.findByText(/Este programa: ≈ R\$\s378,00\/mês/)).toBeInTheDocument();
});

it("catálogo vazio avisa que usa a configuração padrão", async () => {
  api.mockResolvedValue({ ...catalogo, combinacoes: [] });
  const onChange = vi.fn();
  render(<CombinacaoSelect value={null} onChange={onChange} />);
  expect(await screen.findByText(/após a publicação das tarifas/)).toBeInTheDocument();
  expect(onChange).toHaveBeenCalledWith(null);
});
