"use client";

import { useEffect, useState } from "react";
import Modal from "./Modal";
import { LocufySpin } from "./LocufyLogo";
import { apiFetch, ApiError } from "../lib/api";
import {
  ItemInsercaoProgramacao,
  ModoInsercaoProgramacao,
  PapelVinheta,
  ROTULO_PAPEL_VINHETA,
  ResultadoInsercaoPrograma,
} from "../lib/bibliotecaAudio";
import { Programa } from "../lib/types";

type Props = {
  open: boolean;
  onClose: () => void;
  itens: ItemInsercaoProgramacao[];
  onConcluido?: (mensagem: string) => void;
};

const MODOS: { value: ModoInsercaoProgramacao; label: string; descricao: string }[] = [
  {
    value: "por_blocos",
    label: "Separar por blocos — padrão rádio comercial (recomendado)",
    descricao:
      "Máximo 1 vinheta por bloco, extras entram em rotação automática, comerciais agrupados em intervalo e efeitos ficam no cartwall.",
  },
  {
    value: "intercalar",
    label: "Intercalar todos na sequência",
    descricao: "Distribui todos os áudios entre músicas e falas sem empilhar dois seguidos.",
  },
  {
    value: "fim",
    label: "Adicionar no fim da sequência",
    descricao: "Agrupa os áudios no final de cada volta (útil para bloco comercial).",
  },
  {
    value: "inicio",
    label: "Adicionar no início da sequência",
    descricao: "Coloca os áudios no começo da volta do programa.",
  },
];

function resumoHorario(programa: Programa): string {
  const inicio = (programa.horario_inicio || "").slice(0, 5);
  const fim = (programa.horario_fim || "").slice(0, 5);
  return inicio && fim ? `${inicio}–${fim}` : "";
}

function etiquetaItem(item: ItemInsercaoProgramacao): string {
  if (item.tipo === "propaganda") return "Propaganda";
  if (item.papel && ROTULO_PAPEL_VINHETA[item.papel]) {
    return ROTULO_PAPEL_VINHETA[item.papel];
  }
  return "Biblioteca";
}

function formatarPoolTotais(totais?: Record<string, number>): string {
  if (!totais) return "";
  return Object.entries(totais)
    .filter(([, qtd]) => qtd > 0)
    .map(([papel, qtd]) => `${ROTULO_PAPEL_VINHETA[papel as PapelVinheta] ?? papel}: ${qtd}`)
    .join(" · ");
}

export default function InserirNaProgramacaoModal({ open, onClose, itens, onConcluido }: Props) {
  const [programas, setProgramas] = useState<Programa[]>([]);
  const [carregando, setCarregando] = useState(false);
  const [salvando, setSalvando] = useState(false);
  const [erro, setErro] = useState("");
  const [blocosSelecionados, setBlocosSelecionados] = useState<string[]>([]);
  const [programasSelecionados, setProgramasSelecionados] = useState<number[]>([]);
  const [modo, setModo] = useState<ModoInsercaoProgramacao>("por_blocos");
  const [evitarDuplicados, setEvitarDuplicados] = useState(true);
  const [previas, setPrevias] = useState<ResultadoInsercaoPrograma[]>([]);
  const [carregandoPrevia, setCarregandoPrevia] = useState(false);

  useEffect(() => {
    if (!open) return;
    setErro("");
    setModo("por_blocos");
    setEvitarDuplicados(true);
    setBlocosSelecionados(itens.map((i) => i.bloco));
    setPrevias([]);
    setCarregando(true);
    apiFetch<Programa[]>("/config/programas")
      .then((lista) => {
        setProgramas(lista);
        setProgramasSelecionados(lista.length === 1 ? [lista[0].id] : []);
      })
      .catch((err) => setErro(err instanceof ApiError ? err.message : "Erro ao carregar programas"))
      .finally(() => setCarregando(false));
  }, [open, itens]);

  useEffect(() => {
    if (!open || modo !== "por_blocos" || blocosSelecionados.length === 0 || programasSelecionados.length === 0) {
      setPrevias([]);
      setCarregandoPrevia(false);
      return;
    }

    let cancelado = false;
    const timer = window.setTimeout(() => {
      setCarregandoPrevia(true);
      apiFetch<ResultadoInsercaoPrograma[]>("/config/programas/inserir-blocos", {
        method: "POST",
        body: JSON.stringify({
          programa_ids: programasSelecionados,
          blocos: blocosSelecionados,
          modo: "por_blocos",
          evitar_duplicados: evitarDuplicados,
          dry_run: true,
        }),
      })
        .then((res) => {
          if (!cancelado && Array.isArray(res)) setPrevias(res);
        })
        .catch(() => {
          if (!cancelado) setPrevias([]);
        })
        .finally(() => {
          if (!cancelado) setCarregandoPrevia(false);
        });
    }, 150);

    return () => {
      cancelado = true;
      window.clearTimeout(timer);
    };
  }, [open, modo, blocosSelecionados, programasSelecionados, evitarDuplicados]);

  function alternarBloco(bloco: string) {
    setBlocosSelecionados((atual) =>
      atual.includes(bloco) ? atual.filter((b) => b !== bloco) : [...atual, bloco]
    );
  }

  function alternarPrograma(id: number) {
    setProgramasSelecionados((atual) =>
      atual.includes(id) ? atual.filter((p) => p !== id) : [...atual, id]
    );
  }

  const todosProgramasSelecionados =
    programas.length > 0 && programasSelecionados.length === programas.length;

  function alternarTodosProgramas() {
    setProgramasSelecionados(todosProgramasSelecionados ? [] : programas.map((p) => p.id));
  }

  async function confirmar(e: React.FormEvent) {
    e.preventDefault();
    if (blocosSelecionados.length === 0 || programasSelecionados.length === 0) return;

    setSalvando(true);
    setErro("");
    try {
      const resultados = await apiFetch<ResultadoInsercaoPrograma[]>("/config/programas/inserir-blocos", {
        method: "POST",
        body: JSON.stringify({
          programa_ids: programasSelecionados,
          blocos: blocosSelecionados,
          modo,
          evitar_duplicados: evitarDuplicados,
        }),
      });
      const totalAdicionados = resultados.reduce((soma, r) => soma + r.adicionados.length, 0);
      const totalIgnorados = resultados.reduce((soma, r) => soma + r.ignorados.length, 0);
      const resumo =
        totalAdicionados > 0
          ? `${totalAdicionados} bloco(s) inserido(s) em ${resultados.length} programa(s)${
              totalIgnorados > 0 ? ` (${totalIgnorados} ignorado(s))` : ""
            }.`
          : `Nenhum bloco novo adicionado — todos já estavam nos ${resultados.length} programa(s) selecionado(s) ou são efeitos exclusivos do cartwall.`;
      onConcluido?.(resumo);
      onClose();
    } catch (err) {
      setErro(err instanceof ApiError ? err.message : "Erro ao inserir na programação");
    } finally {
      setSalvando(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Inserir na programação existente"
      footer={
        <div className="flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl px-4 py-2.5 text-sm font-medium text-fg/65 hover:text-fg"
          >
            Cancelar
          </button>
          <button
            type="submit"
            form="form-inserir-programacao"
            disabled={salvando || blocosSelecionados.length === 0 || programasSelecionados.length === 0}
            className="rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-medium text-on-brand hover:bg-brand-600 disabled:opacity-50"
          >
            {salvando
              ? "Inserindo…"
              : `Inserir em ${programasSelecionados.length} programa${programasSelecionados.length === 1 ? "" : "s"}`}
          </button>
        </div>
      }
    >
      <form id="form-inserir-programacao" onSubmit={confirmar} className="space-y-5">
        {erro && <p role="alert" className="text-sm text-laranja">{erro}</p>}

        <div>
          <p className="block text-sm font-medium text-fg/80 mb-2">
            Áudios selecionados ({blocosSelecionados.length} de {itens.length})
          </p>
          <div className="max-h-36 overflow-y-auto space-y-1.5 rounded-xl border border-border-strong bg-bg/50 p-2.5">
            {itens.map((item) => (
              <label
                key={item.bloco}
                className="flex items-center gap-2 rounded-lg px-2 py-1 text-sm text-fg hover:bg-fg/5 cursor-pointer"
              >
                <input
                  type="checkbox"
                  checked={blocosSelecionados.includes(item.bloco)}
                  onChange={() => alternarBloco(item.bloco)}
                />
                <span className="truncate flex-1">{item.nome}</span>
                <span className="shrink-0 rounded-full bg-fg/5 px-2 py-0.5 font-mono text-[10px] uppercase text-fg/65">
                  {etiquetaItem(item)}
                </span>
              </label>
            ))}
          </div>
        </div>

        <div>
          <div className="flex items-center justify-between mb-2">
            <p className="text-sm font-medium text-fg/80">Programas de destino</p>
            {programas.length > 1 && (
              <button
                type="button"
                onClick={alternarTodosProgramas}
                className="text-xs font-medium text-acento-claro hover:text-acento-dim"
              >
                {todosProgramasSelecionados ? "Desmarcar todos" : "Selecionar todos"}
              </button>
            )}
          </div>
          {carregando ? (
            <p className="flex items-center gap-2 text-sm text-fg/65">
              <LocufySpin size={16} /> Carregando programas…
            </p>
          ) : programas.length === 0 ? (
            <p className="text-sm text-fg/65">
              Nenhum programa cadastrado ainda. Crie um em Programação primeiro.
            </p>
          ) : (
            <div className="max-h-48 overflow-y-auto space-y-1.5 rounded-xl border border-border-strong bg-bg/50 p-2.5">
              {programas.map((programa) => (
                <label
                  key={programa.id}
                  className="flex items-center gap-2.5 rounded-lg px-2 py-1.5 text-sm text-fg hover:bg-fg/5 cursor-pointer"
                >
                  <input
                    type="checkbox"
                    checked={programasSelecionados.includes(programa.id)}
                    onChange={() => alternarPrograma(programa.id)}
                  />
                  <span className="min-w-0 flex-1 truncate font-medium">{programa.nome}</span>
                  <span className="shrink-0 font-mono text-xs text-fg/65">{resumoHorario(programa)}</span>
                  {programa.relogio_hora && (
                    <span className="shrink-0 rounded-full bg-acento/10 px-2 py-0.5 font-mono text-[10px] text-acento-claro">
                      Relógio
                    </span>
                  )}
                </label>
              ))}
            </div>
          )}
        </div>

        <div>
          <p className="block text-sm font-medium text-fg/80 mb-2">Como inserir na sequência</p>
          <div className="space-y-2">
            {MODOS.map((opcao) => (
              <label
                key={opcao.value}
                className={`flex items-start gap-2.5 rounded-xl border px-3 py-2.5 text-sm cursor-pointer transition-colors ${
                  modo === opcao.value
                    ? "border-acento-claro/60 bg-acento/5"
                    : "border-border-strong hover:bg-fg/5"
                }`}
              >
                <input
                  type="radio"
                  name="modo-insercao"
                  checked={modo === opcao.value}
                  onChange={() => setModo(opcao.value)}
                  className="mt-0.5"
                />
                <span>
                  <span className="block font-medium text-fg">{opcao.label}</span>
                  <span className="block text-xs text-fg/65">{opcao.descricao}</span>
                </span>
              </label>
            ))}
          </div>
        </div>

        {modo === "por_blocos" && programasSelecionados.length > 0 && blocosSelecionados.length > 0 && (
          <div
            data-testid="previa-por-blocos"
            className="rounded-xl border border-acento-claro/30 bg-acento/5 p-3 space-y-2.5"
          >
            <div className="flex items-center justify-between gap-2">
              <p className="text-xs font-mono font-semibold uppercase tracking-wide text-acento-claro">
                Prévia da estrutura por blocos
              </p>
              {carregandoPrevia && (
                <span className="inline-flex items-center gap-1 text-xs text-fg/65">
                  <LocufySpin size={12} /> Calculando…
                </span>
              )}
            </div>
            {previas.length > 0 && (
              <div className="space-y-2.5 max-h-48 overflow-y-auto">
                {previas.map((previa) => {
                  const resumoPool = formatarPoolTotais(previa.pool_totais);
                  return (
                    <div
                      key={previa.programa_id}
                      className="rounded-lg border border-border bg-bg/70 px-3 py-2 space-y-1.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-fg truncate">{previa.nome}</span>
                        {previa.usa_relogio && (
                          <span className="shrink-0 rounded-full bg-acento/10 px-2 py-0.5 font-mono text-[10px] text-acento-claro">
                            Rotação do Relógio
                          </span>
                        )}
                      </div>
                      {!previa.usa_relogio && previa.blocos_resumo && previa.blocos_resumo.length > 0 && (
                        <div className="flex flex-wrap gap-1.5">
                          {previa.blocos_resumo.map((seg, idx) => (
                            <span
                              key={`${seg.rotulo}-${idx}`}
                              className={`rounded-full px-2 py-0.5 font-mono text-[10px] border ${
                                seg.tipo === "break"
                                  ? "border-ciano/40 bg-ciano/10 text-ciano"
                                  : "border-border-strong bg-bg text-fg/75"
                              }`}
                            >
                              {seg.rotulo} ({seg.itens.length}
                              {seg.tipo === "bloco" ? ` · ${seg.vinhetas_count} vinheta` : ""})
                            </span>
                          ))}
                        </div>
                      )}
                      {resumoPool && (
                        <p className="text-[11px] text-fg/70">
                          Rotação ativa: <span className="font-medium text-fg">{resumoPool}</span>
                        </p>
                      )}
                      {previa.avisos && previa.avisos.length > 0 && (
                        <ul className="space-y-0.5 text-[11px] text-fg/65">
                          {previa.avisos.map((aviso, idx) => (
                            <li key={idx}>• {aviso}</li>
                          ))}
                        </ul>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

        <label className="flex items-center gap-2 text-sm text-fg/80 cursor-pointer">
          <input
            type="checkbox"
            checked={evitarDuplicados}
            onChange={(e) => setEvitarDuplicados(e.target.checked)}
          />
          Evitar duplicados (pular áudios que já estão na programação ou na rotação)
        </label>
      </form>
    </Modal>
  );
}
