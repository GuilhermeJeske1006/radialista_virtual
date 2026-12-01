"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "../lib/api";
import Paginacao, { paginar } from "./Paginacao";
import { CatalogoCombinacoes, Combinacao, HorarioPrograma, consumoMensalEstimado, nomeModelo, reais } from "../lib/combinacoes";
import { DIAS_SEMANA_LABEL } from "../lib/types";

type ProgramaConta = HorarioPrograma & { id: number; nome: string; radio_config_id?: number };
// Uma configuração da conta (WhatsApp ou programa) com o modelo que ela usa de fato hoje.
type Linha = { chave: string; nome: string; detalhe: string; programa: ProgramaConta | null; texto?: string; voz?: string };

const CARD = "space-y-5 bg-surface rounded-3xl border border-border-strong shadow-theme-xs p-6";
const POR_PAGINA = 6;

function horario(p: ProgramaConta) {
  const faixa = `${p.horario_inicio.slice(0, 5)}–${p.horario_fim.slice(0, 5)}`;
  if (p.data_especifica) return `${faixa} · ${new Date(`${p.data_especifica}T00:00`).toLocaleDateString("pt-BR")}`;
  const dias = p.dias_semana.length === 0 || p.dias_semana.length === 7
    ? "todos os dias" : [...p.dias_semana].sort().map(d => DIAS_SEMANA_LABEL[d]).join(", ");
  return `${faixa} · ${dias}`;
}

// Plano único (01/12/2026): o cliente não escolhe modelo. A tela só mostra o que cada programa usa e quanto custa.
// Todas as linhas usam o plano oferecido pelo catálogo; só o que ainda não foi publicado cai no padrão do sistema.
function montarLinhas(programas: ProgramaConta[], catalogo: CatalogoCombinacoes | null): Linha[] {
  const padrao = catalogo?.padrao;
  return [
    { chave: "whatsapp", nome: "Atendimento WhatsApp", detalhe: "Respostas de texto aos ouvintes", programa: null, texto: padrao?.texto },
    ...programas.map((p): Linha => ({ chave: String(p.id), nome: p.nome, detalhe: horario(p), programa: p,
      texto: padrao?.texto, voz: padrao?.voz })),
  ];
}

function Modelos({ texto, voz }: { texto?: string; voz?: string }) {
  return <span className="text-xs text-fg/65">
    {texto && <>Texto: <span translate="no">{nomeModelo(texto)}</span></>}
    {voz && <> · Voz: <span translate="no">{nomeModelo(voz)}</span></>}
  </span>;
}

export default function ModelosConsumo() {
  const [programas, setProgramas] = useState<ProgramaConta[]>([]);
  const [plano, setPlano] = useState<Combinacao | null>(null);
  const [catalogo, setCatalogo] = useState<CatalogoCombinacoes | null>(null);
  const [carregado, setCarregado] = useState(false);
  const [pagina, setPagina] = useState(1);
  const [erro, setErro] = useState("");

  useEffect(() => {
    Promise.all([
      apiFetch<ProgramaConta[]>("/config/programas"),
      // Sem catálogo publicado a lista ainda aparece, só sem preço.
      apiFetch<CatalogoCombinacoes>("/billing/combinacoes").catch(() => null),
    ])
      .then(([p, c]) => { setProgramas(p); setCatalogo(c); setPlano(c?.combinacoes[0] ?? null); })
      .catch(() => setErro("Não foi possível carregar os programas. Atualize a página para tentar de novo."))
      .finally(() => setCarregado(true));
  }, []);

  const linhas = montarLinhas(programas, catalogo);
  const paginaAtual = paginar(linhas, pagina, POR_PAGINA);

  return <section className={CARD} aria-labelledby="modelos-titulo">
    <div>
      <h2 id="modelos-titulo" className="font-display text-lg font-bold text-fg">Locução em uso</h2>
      <p className="mt-1 text-sm text-fg/65">
        Todos os programas usam o mesmo locutor Locufy: um modelo de texto escreve as falas e uma voz as transforma em
        áudio. Não há nada a escolher. O que muda o preço é o tipo de programa, porque programas com mais conversa têm
        mais fala.
      </p>
    </div>
    {!carregado && <p role="status" className="text-sm text-fg/65">Carregando programas…</p>}
    {erro && <p role="alert" className="text-sm text-laranja">{erro}</p>}

    {carregado && !erro && <div className="space-y-3">
      <ul className="divide-y divide-border-strong rounded-xl border border-border-strong">
        {paginaAtual.itens.map(l => <li key={l.chave} className="grid gap-3 p-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)] sm:items-center">
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold text-fg">{l.nome}</p>
            <p className="text-xs text-fg/65 tabular-nums">{l.detalhe}</p>
          </div>
          <div className="min-w-0">
            <p className="text-sm font-medium text-fg">{l.programa ? plano?.nome ?? "Locutor Locufy" : l.texto ? nomeModelo(l.texto) : "Padrão"}</p>
            <Modelos texto={l.texto} voz={l.voz} />
            {l.programa && plano && <p className="text-xs text-fg/65 tabular-nums">
              ≈ {reais(consumoMensalEstimado(plano, l.programa))}/mês de uso em um programa musical
            </p>}
          </div>
        </li>)}
      </ul>
      <Paginacao rotulo="Páginas dos programas" pagina={paginaAtual.pagina} totalPaginas={paginaAtual.totalPaginas} onMudar={setPagina} />
      {plano?.por_perfil && plano.por_perfil.length > 1 && <div className="rounded-xl bg-fg/5 p-3 text-xs text-fg/80">
        <p className="font-medium text-fg">Preço estimado por hora de programa no ar, por tipo de programa</p>
        <ul className="mt-1 space-y-0.5 tabular-nums">
          {plano.por_perfil.map(perfil => <li key={perfil.id}>
            {perfil.nome}: ≈ {reais(perfil.preco_hora_brl)} por hora ({perfil.minutos_fala_por_hora} min de fala)
          </li>)}
        </ul>
      </div>}
      {programas.length === 0 && <p className="text-sm text-fg/65">
        Crie um programa em <Link href="/programas" className="font-medium text-acento-claro hover:underline">Programas</Link> para ver a locução e o custo dele.
      </p>}
    </div>}
  </section>;
}
