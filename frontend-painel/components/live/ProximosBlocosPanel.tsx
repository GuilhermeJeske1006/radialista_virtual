"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "../../lib/api";
import { FormatoPrograma, Patrocinador, Programa, rotuloBloco } from "../../lib/types";
import { BibliotecaAudioItem } from "../../lib/bibliotecaAudio";
import { blocosExtrasDoFormato, ehMusical, roteiroDoFormato, tipoMusical } from "../../lib/formatoPrograma";
import { RelogioAoVivo } from "../../lib/liveTypes";
import { formatarMinSeg } from "../../lib/relogio";

// Porta em JS a logica de _tipo_proximo_bloco (backend/app/live/router.py) -- so os TIPOS,
// sem gerar conteudo real (LLM/TTS) antecipadamente. Fiel a parte deterministica do motor;
// duas simplificacoes documentadas abaixo (ambas ja avisadas na legenda da UI):
//
// 1. Nao simula a chance de 15% da IA emendar um "comentario" extra fora da sequencia
//    (programa.ia_pode_adicionar_blocos) -- so mostra um aviso quando essa flag esta ligada.
// 2. Bloco customizado sem prefixo reconhecido (ex.: "chamame e xote") e' classificado no
//    backend via LLM+cache (_classificar_bloco_customizado) pra decidir se e' um "encerramento"
//    disfarcado; aqui tratamos como o proprio texto (sem chamada de LLM), entao um "encerramento"
//    digitado sem esse prefixo pode nao ser filtrado do loop como seria no motor real.
//
// O ciclo e o roteiro com a estrutura vazia vêm do formato do programa (F6, lib/formatoPrograma.ts):
// musical = abertura só na largada e roteiro pelo deslocamento (n-1); os outros formatos seguem
// a estrutura do programa ou, vazia, o roteiro do formato com o mesmo deslocamento.

const TIPOS_COM_COMPORTAMENTO = ["musica", "noticia", "chamada_ouvinte", "abertura", "comentario", "encerramento"];

const PATROCINADOR_RE = /^patrocinador:(\d+)$/;
const VINHETA_RE = /^vinheta:(\d+|abertura|passagem|ida_intervalo|volta_intervalo)$/;

function semAcento(texto: string): string {
  return texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "");
}

function categoriaBlocoAproximada(tipo: string): string {
  if (PATROCINADOR_RE.test(tipo) || VINHETA_RE.test(tipo)) return tipo;
  const normalizado = semAcento(tipo.trim().toLowerCase());
  for (const base of TIPOS_COM_COMPORTAMENTO) {
    if (normalizado === base || normalizado.startsWith(`${base} `)) return base;
  }
  return normalizado;
}

function tipoDoBloco(estruturaBlocos: string[], totalFalas: number, roteiroFormato: string[]): string {
  const roteiroCustom = estruturaBlocos
    .map((t) => t.trim())
    .filter((t) => t && categoriaBlocoAproximada(t) !== "encerramento");

  if (roteiroCustom.length === 0) {
    if (totalFalas === 0) return "abertura";
    return roteiroFormato[(totalFalas - 1) % roteiroFormato.length];
  }
  return roteiroCustom[totalFalas % roteiroCustom.length];
}

function proximosTipos(
  estruturaBlocos: string[],
  totalFalasAtual: number,
  quantidade: number,
  roteiroFormato: string[],
): string[] {
  return Array.from({ length: quantidade }, (_, i) => tipoDoBloco(estruturaBlocos, totalFalasAtual + i, roteiroFormato));
}

type Props = {
  programa: Programa | null;
  totalFalas: number;
  variant?: "card" | "strip";
  /** Campo `relogio` da última resposta de /proxima (só em programa com relógio da hora). */
  relogioAoVivo?: RelogioAoVivo | null;
};

function horaLocal(iso: string): string {
  return new Date(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

// Com relógio da hora (F1), a ordem vem do horário (backend app/live/relogio.py): a prévia por
// contagem de falas seria falsa. Mostra o relógio, a etapa atual e o próximo compromisso.
function AvisoRelogio({ programa, relogioAoVivo, variant }: {
  programa: Programa;
  relogioAoVivo?: RelogioAoVivo | null;
  variant: "card" | "strip";
}) {
  const preset = programa.relogio_hora?.preset;
  const compromisso = relogioAoVivo?.proximo_compromisso;
  return (
    <div className={variant === "strip" ? "" : "mt-4"}>
      <p className="text-sm text-fg/80">
        {`Segue o relógio ${preset ?? "personalizado"}: a ordem vem do horário.`}
      </p>
      {relogioAoVivo && (
        <ul className="mt-2 space-y-1 text-xs text-fg/65">
          <li>
            {`Etapa: ${relogioAoVivo.etapa.rotulo || relogioAoVivo.etapa.tipo} (${formatarMinSeg(relogioAoVivo.etapa.inicio_s)} da hora)`}
          </li>
          {compromisso && (
            <li>{`Próximo horário fixo: ${compromisso.rotulo || compromisso.tipo} às ${horaLocal(compromisso.inicio)}`}</li>
          )}
        </ul>
      )}
    </div>
  );
}

const QUANTIDADE_PREVIEW = 5;

export default function ProximosBlocosPanel({ programa, totalFalas, variant = "card", relogioAoVivo }: Props) {
  const [patrocinadores, setPatrocinadores] = useState<Patrocinador[]>([]);
  const [vinhetas, setVinhetas] = useState<BibliotecaAudioItem[]>([]);
  // Catálogo de formatos (F6); vazio = espelho local de lib/formatoPrograma.ts.
  const [formatos, setFormatos] = useState<FormatoPrograma[]>([]);

  useEffect(() => {
    apiFetch<Patrocinador[]>("/patrocinadores")
      .then(setPatrocinadores)
      .catch(() => setPatrocinadores([]));
    apiFetch<BibliotecaAudioItem[]>("/biblioteca-audio")
      .then(setVinhetas)
      .catch(() => setVinhetas([]));
    apiFetch<FormatoPrograma[]>("/config/formatos")
      .then((lista) => setFormatos(Array.isArray(lista) ? lista : []))
      .catch(() => setFormatos([]));
  }, []);

  if (!programa) return null;

  if (programa.relogio_hora) {
    if (variant === "strip") {
      return (
        <div>
          <p className="text-xs font-mono font-semibold uppercase tracking-wide text-fg/65 mb-2">A seguir na grade</p>
          <AvisoRelogio programa={programa} relogioAoVivo={relogioAoVivo} variant={variant} />
        </div>
      );
    }
    return (
      <section className="bg-surface rounded-3xl border border-border-strong shadow-theme-xs p-6">
        <h2 className="font-display text-base font-bold text-fg">Próximos blocos</h2>
        <AvisoRelogio programa={programa} relogioAoVivo={relogioAoVivo} variant={variant} />
      </section>
    );
  }

  const nomesPatrocinadores = Object.fromEntries(patrocinadores.map((p) => [p.id, p.nome]));
  const nomesVinhetas = Object.fromEntries(vinhetas.map((v) => [v.id, v.nome]));
  const musical = ehMusical(programa, formatos);
  const roteiroFormato = roteiroDoFormato(programa, formatos);
  // Aviso de blocos extras só quando o formato permite (D23) e o programa liga a flag.
  const blocosExtras = blocosExtrasDoFormato(programa, formatos) && programa.ia_pode_adicionar_blocos;
  const tipos = musical
    ? Array.from({ length: QUANTIDADE_PREVIEW }, (_, i) => tipoMusical(programa.estrutura_blocos, totalFalas + i, roteiroFormato))
    : proximosTipos(programa.estrutura_blocos, totalFalas, QUANTIDADE_PREVIEW, roteiroFormato);

  const lista = (
    <ol
      className={variant === "strip" ? "flex gap-2 overflow-x-auto pb-1" : "mt-4 space-y-2"}
      tabIndex={variant === "strip" ? 0 : undefined}
      aria-label={variant === "strip" ? "Próximos blocos na grade" : undefined}
    >
      {tipos.map((tipo, i) =>
        variant === "strip" ? (
          <li
            key={i}
            className={`shrink-0 whitespace-nowrap rounded-xl border px-3 py-1.5 text-xs ${
              i === 0
                ? "bg-acento/10 border-acento-claro/30 text-acento-claro font-semibold"
                : "bg-bg border-border-strong text-fg/65"
            }`}
          >
            {i === 0 && "▶ "}
            {rotuloBloco(tipo, nomesPatrocinadores, nomesVinhetas)}
          </li>
        ) : (
          <li
            key={i}
            className={`flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm ${
              i === 0 ? "bg-acento/10 border border-acento-claro/25 text-acento-claro font-medium" : "text-fg/65"
            }`}
          >
            <span className="font-mono text-xs w-5 shrink-0">{i === 0 ? "▶" : i + 1}</span>
            <span className="min-w-0 truncate">{rotuloBloco(tipo, nomesPatrocinadores, nomesVinhetas)}</span>
            {i === 0 && <span className="ml-auto text-xs font-mono shrink-0">a seguir</span>}
          </li>
        )
      )}
    </ol>
  );

  if (variant === "strip") {
    return (
      <div>
        <p className="text-xs font-mono font-semibold uppercase tracking-wide text-fg/65 mb-2">A seguir na grade</p>
        <div className="relative">
          {lista}
          <div className="pointer-events-none absolute right-0 top-0 bottom-1.5 w-10 bg-linear-to-l from-surface to-transparent" />
        </div>
        {blocosExtras && (
          <p className="text-xs text-fg/65 mt-2">A IA pode ocasionalmente inserir um comentário extra fora dessa sequência.</p>
        )}
      </div>
    );
  }

  return (
    <section className="bg-surface rounded-3xl border border-border-strong shadow-theme-xs p-6">
      <h2 className="font-display text-base font-bold text-fg">Próximos blocos</h2>
      <p className="text-sm text-fg/65 mt-1">
        Sequência planejada para este programa. Só os tipos — o conteúdo real (texto, música) só é gerado
        na hora de ir ao ar.
      </p>
      {lista}
      {blocosExtras && (
        <p className="text-xs text-fg/65 mt-3">
          A IA pode ocasionalmente inserir um comentário extra fora dessa sequência.
        </p>
      )}
    </section>
  );
}
