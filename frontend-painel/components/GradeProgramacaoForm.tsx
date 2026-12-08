"use client";

import { useEffect, useState } from "react";
import { apiFetch, ApiError } from "../lib/api";
import { CategoriaVinheta, normalizarPrograma, Patrocinador, Programa } from "../lib/types";
import { janelaSegundos } from "../lib/duracaoBloco";
import { BibliotecaAudioItem, ResultadoInsercaoPrograma } from "../lib/bibliotecaAudio";
import RadialistasProgramaSection from "./RadialistasProgramaSection";
import RoteiroBlocosEditor from "./RoteiroBlocosEditor";
import { LocufySpin } from "./LocufyLogo";

function semCamposSistema(p: Programa) {
  const { id, radio_config_id, ...dados } = p;
  return dados;
}

type Props = {
  programaId: number;
};

export default function GradeProgramacaoForm({ programaId }: Props) {
  const [programa, setPrograma] = useState<Programa | null>(null);
  const [patrocinadores, setPatrocinadores] = useState<Patrocinador[]>([]);
  const [vinhetas, setVinhetas] = useState<BibliotecaAudioItem[]>([]);
  const [categorias, setCategorias] = useState<CategoriaVinheta[]>([]);
  const [carregando, setCarregando] = useState(true);
  const [salvando, setSalvando] = useState(false);
  const [reorganizando, setReorganizando] = useState(false);
  const [mensagem, setMensagem] = useState("");
  const [avisosReorganizacao, setAvisosReorganizacao] = useState<string[]>([]);
  const [erro, setErro] = useState("");

  useEffect(() => {
    setCarregando(true);
    apiFetch<Programa>(`/config/programas/${programaId}`)
      .then((dados) => setPrograma(normalizarPrograma(dados)))
      .catch((err) => setErro(err instanceof ApiError ? err.message : "Erro ao carregar programa"))
      .finally(() => setCarregando(false));
    apiFetch<Patrocinador[]>("/patrocinadores")
      .then(setPatrocinadores)
      .catch(() => setPatrocinadores([]));
    apiFetch<BibliotecaAudioItem[]>("/biblioteca-audio")
      .then(setVinhetas)
      .catch(() => setVinhetas([]));
    apiFetch<CategoriaVinheta[]>("/categorias-vinheta")
      .then(setCategorias)
      .catch(() => setCategorias([]));
  }, [programaId]);

  function atualizarBlocos(blocos: string[]) {
    if (!programa) return;
    setPrograma({ ...programa, estrutura_blocos: blocos });
  }

  async function salvar() {
    if (!programa) return;
    setSalvando(true);
    setErro("");
    setMensagem("");
    setAvisosReorganizacao([]);
    try {
      const atualizado = await apiFetch<Programa>(`/config/programas/${programaId}`, {
        method: "PUT",
        body: JSON.stringify(semCamposSistema(programa)),
      });
      setPrograma(normalizarPrograma(atualizado));
      setMensagem("Programação salva.");
    } catch (err) {
      setErro(err instanceof ApiError ? err.message : "Erro ao salvar");
    } finally {
      setSalvando(false);
    }
  }

  async function reorganizarPorBlocos() {
    if (!programa) return;
    setReorganizando(true);
    setErro("");
    setMensagem("");
    setAvisosReorganizacao([]);
    try {
      const resultado = await apiFetch<ResultadoInsercaoPrograma>(
        `/config/programas/${programaId}/reorganizar-blocos`,
        { method: "POST" }
      );
      setPrograma({ ...programa, estrutura_blocos: resultado.estrutura_blocos });
      setAvisosReorganizacao(resultado.avisos ?? []);
      setMensagem("Programação reorganizada por blocos no padrão rádio comercial (máximo 1 vinheta por bloco).");
    } catch (err) {
      setErro(err instanceof ApiError ? err.message : "Erro ao reorganizar programação");
    } finally {
      setReorganizando(false);
    }
  }

  if (carregando) {
    return (
      <p className="flex items-center gap-2 text-sm text-fg/65">
        <LocufySpin size={16} /> Carregando…
      </p>
    );
  }

  if (!programa) {
    return <p className="text-sm text-laranja">{erro || "Programa não encontrado."}</p>;
  }

  return (
    <div className="bg-surface rounded-3xl border border-border-strong shadow-theme-xs p-6">
      <h2 className="font-display text-lg font-bold text-fg mb-1">Roteiro do programa · {programa.nome}</h2>
      <p className="text-sm text-fg/65 mb-5">
        Arraste vinhetas, propagandas e blocos automáticos da paleta pra sequência (ou clique pra adicionar no
        fim). O ao vivo segue essa sequência em loop. Durações abaixo são estimativas — o motor real varia por
        prosódia e a IA pode inserir blocos extra.
      </p>

      {erro && <p className="text-sm text-laranja mb-4">{erro}</p>}
      {mensagem && <p className="text-sm text-ciano mb-4">{mensagem}</p>}
      {avisosReorganizacao.length > 0 && (
        <ul className="mb-4 rounded-xl border border-border-strong bg-bg/50 px-3.5 py-2.5 text-xs text-fg/75 space-y-1">
          {avisosReorganizacao.map((aviso, idx) => (
            <li key={idx}>• {aviso}</li>
          ))}
        </ul>
      )}

      <RoteiroBlocosEditor
        blocos={programa.estrutura_blocos}
        onChange={atualizarBlocos}
        patrocinadores={patrocinadores}
        vinhetas={vinhetas}
        categorias={categorias}
        janelaSegundos={janelaSegundos(programa.horario_inicio, programa.horario_fim)}
      />

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={salvar}
          disabled={salvando || reorganizando}
          className="rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-medium text-on-brand hover:bg-brand-600 disabled:opacity-60"
        >
          {salvando ? "Salvando…" : "Salvar programação"}
        </button>
        <button
          type="button"
          onClick={reorganizarPorBlocos}
          disabled={salvando || reorganizando}
          title="Separa vinhetas por blocos (máx. 1 por bloco), coloca extras em rotação e agrupa comerciais em intervalo"
          className="rounded-xl border border-border-strong px-4 py-2.5 text-sm font-medium text-fg/80 hover:bg-fg/5 disabled:opacity-60"
        >
          {reorganizando ? "Reorganizando…" : "Reorganizar por blocos"}
        </button>
      </div>

      <hr className="border-border my-5" />
      <section>
        <h3 className="font-mono text-xs uppercase tracking-wide text-acento-claro mb-2">Elenco do programa</h3>
        <p className="text-xs text-fg/65 mb-2">
          Quem participa do diálogo — o motor já monta a conversa entre todos automaticamente, sem precisar
          apontar radialista por bloco.
        </p>
        <RadialistasProgramaSection programaId={programaId} />
      </section>
    </div>
  );
}
