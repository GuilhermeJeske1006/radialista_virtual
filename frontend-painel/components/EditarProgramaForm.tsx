"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import ConfirmDialog from "./ConfirmDialog";
import TagInput from "./TagInput";
import RoteiroBlocosEditor from "./RoteiroBlocosEditor";
import QuadrosFixosInput from "./QuadrosFixosInput";
import FeriadosMunicipaisInput from "./FeriadosMunicipaisInput";
import RadialistasProgramaSection from "./RadialistasProgramaSection";
import PecasReservaSection from "./PecasReservaSection";
import FalasRevisaoPanel from "./FalasRevisaoPanel";
import CortesProgramaPanel from "./CortesProgramaPanel";
import RelatorioProgramaPanel from "./RelatorioProgramaPanel";
import FontesNoticiaSection from "./FontesNoticiaSection";
import DescobertaFontesPrograma from "./DescobertaFontesPrograma";
import PautaDoDiaSection from "./PautaDoDiaSection";
import VinhetasProgramaSection, { marcarVinhetasCriadas } from "./VinhetasProgramaSection";
import RelogioHoraEditor from "./RelogioHoraEditor";
import PersonaPrograma from "./PersonaPrograma";
import { apiFetch, ApiError } from "../lib/api";
import {
  CategoriaVinheta,
  DIAS_SEMANA_LABEL,
  FormatoPrograma,
  normalizarPrograma,
  Patrocinador,
  PresetRelogio,
  Programa,
  PROGRAMA_VAZIO,
  ProgramaIAPreview,
  RadioPerfil,
  RelogioHora,
  ROTEIRO_JORNALISMO,
  rotuloBloco,
  TipoRadio,
} from "../lib/types";
import { janelaSegundos } from "../lib/duracaoBloco";
import { definicaoDoFormato, FORMATO_PADRAO, formatosImplementados } from "../lib/formatoPrograma";
import { BibliotecaAudioItem } from "../lib/bibliotecaAudio";
import { CORES_BLOCO, kindDoBloco } from "../lib/blocoVisual";
import { LocufySpin } from "./LocufyLogo";
import { useAvisoAlteracoes } from "../lib/useAvisoAlteracoes";

const inputClass =
  "w-full rounded-xl border border-border-strong bg-bg px-3 py-2 text-sm text-fg placeholder:text-fg/65 focus:outline-none focus:border-acento-claro/50 focus:ring-2 focus:ring-acento-claro/20";
const labelClass = "block text-sm font-medium text-fg/80 mb-1.5";

function semCamposSistema(p: Programa) {
  const { id, radio_config_id, ...dados } = p;
  return dados;
}

function alternarDia(dias: number[], dia: number): number[] {
  return dias.includes(dia) ? dias.filter((d) => d !== dia) : [...dias, dia].sort();
}

type EditarProgramaFormProps = {
  /** null = formulario de criacao -- so faz POST quando o usuario clica em Salvar. */
  programaId: number | null;
  /** obrigatorio quando programaId e' null: radialista dono do programa novo. */
  radioConfigId?: number;
  /** so' usado no formulario de criacao (programaId === null), pra pre-preencher campos
   * (ex.: dia/horario escolhidos ao clicar num slot vazio da grade semanal). */
  valoresIniciais?: Partial<Programa>;
  onSalvo?: (programa: Programa) => void;
  onExcluido?: () => void;
};

export default function EditarProgramaForm({
  programaId,
  radioConfigId,
  valoresIniciais,
  onSalvo,
  onExcluido,
}: EditarProgramaFormProps) {
  const [programa, setPrograma] = useState<Programa | null>(null);
  // Última versão salva/carregada -- diferença em relação a `programa` = alteração pendente.
  const [original, setOriginal] = useState("");
  const [carregando, setCarregando] = useState(true);
  const [salvando, setSalvando] = useState(false);
  const [mensagem, setMensagem] = useState("");
  const [erro, setErro] = useState("");
  const [confirmandoExclusao, setConfirmandoExclusao] = useState(false);
  const [patrocinadores, setPatrocinadores] = useState<Patrocinador[]>([]);
  const [vinhetas, setVinhetas] = useState<BibliotecaAudioItem[]>([]);
  const [categorias, setCategorias] = useState<CategoriaVinheta[]>([]);
  const [presetsRelogio, setPresetsRelogio] = useState<PresetRelogio[]>([]);
  const [iaAberto, setIaAberto] = useState(false);
  const [descricaoIA, setDescricaoIA] = useState("");
  const [gerandoIA, setGerandoIA] = useState(false);
  const [erroIA, setErroIA] = useState("");
  const [tipoRadioConta, setTipoRadioConta] = useState("");
  const [nomeRadio, setNomeRadio] = useState("");
  // Identidade da rádio (Account), somente leitura aqui: edita-se em /configuracoes (F6, D16).
  const [radioPerfil, setRadioPerfil] = useState<RadioPerfil | null>(null);
  // Catálogo de formatos (F6); vazio = espelho local de lib/formatoPrograma.ts, sem os textos.
  const [formatos, setFormatos] = useState<FormatoPrograma[]>([]);
  const [tiposRadio, setTiposRadio] = useState<TipoRadio[]>([]);
  const [avisosIA, setAvisosIA] = useState<string[]>([]);
  const [instrucaoAjuste, setInstrucaoAjuste] = useState("");
  const [ajustandoIA, setAjustandoIA] = useState(false);
  const [buscandoFontes, setBuscandoFontes] = useState(false);
  const aplicarFontes = useCallback((noticias: string[], pesquisa: string[], habilitarPesquisa: boolean) => {
    setPrograma((atual) => atual ? { ...atual, fontes_noticias: noticias, fontes_pesquisa: pesquisa,
      pode_pesquisar: habilitarPesquisa || atual.pode_pesquisar } : atual);
  }, []);

  useEffect(() => {
    apiFetch<RadioPerfil>("/config/radio")
      .then((radio) => { setRadioPerfil(radio); setTipoRadioConta(radio.tipo_radio); setNomeRadio(radio.nome_radio); })
      .catch(() => {});
    apiFetch<TipoRadio[]>("/config/tipos-radio")
      .then(setTiposRadio)
      .catch(() => {});
    apiFetch<FormatoPrograma[]>("/config/formatos")
      .then((lista) => setFormatos(Array.isArray(lista) ? lista : []))
      .catch(() => setFormatos([]));
    apiFetch<PresetRelogio[]>("/config/relogios/presets")
      .then((presets) => setPresetsRelogio(Array.isArray(presets) ? presets : []))
      .catch(() => setPresetsRelogio([]));
  }, []);

  const labelTipoRadioConta = tiposRadio.find((t) => t.value === tipoRadioConta)?.label;

  // Depois que o POST de criacao roda (dentro de salvar()), guarda o id criado aqui --
  // programaId (prop) continua null enquanto o pai (pagina/modal) nao navegar/atualizar,
  // entao o formulario passa a se comportar como edicao sem depender disso.
  const [idCriado, setIdCriado] = useState<number | null>(null);
  const idEfetivo = programaId ?? idCriado;
  const criando = idEfetivo === null;

  useEffect(() => {
    if (idEfetivo === null) {
      const vazio = normalizarPrograma({ id: 0, radio_config_id: radioConfigId ?? 0, ...PROGRAMA_VAZIO, ...valoresIniciais });
      setPrograma(vazio);
      setOriginal(JSON.stringify(vazio));
      setCarregando(false);
    } else {
      setCarregando(true);
      apiFetch<Programa>(`/config/programas/${idEfetivo}`)
        .then((dados) => {
          const normalizado = normalizarPrograma(dados);
          setPrograma(normalizado);
          setOriginal(JSON.stringify(normalizado));
        })
        .catch((err) => setErro(err instanceof ApiError ? err.message : "Erro ao carregar programa"))
        .finally(() => setCarregando(false));
    }
    apiFetch<Patrocinador[]>("/patrocinadores")
      .then(setPatrocinadores)
      .catch(() => setPatrocinadores([]));
    apiFetch<BibliotecaAudioItem[]>("/biblioteca-audio")
      .then(setVinhetas)
      .catch(() => setVinhetas([]));
    apiFetch<CategoriaVinheta[]>("/categorias-vinheta")
      .then(setCategorias)
      .catch(() => setCategorias([]));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [idEfetivo]);

  // Regerar/recolocar vinhetas mexe na estrutura_blocos no backend -- so' atualiza esse campo
  // (e a lista de vinhetas pros rotulos), sem descartar o que o usuario esta editando no resto.
  function recarregarEstrutura() {
    if (idEfetivo === null) return;
    apiFetch<Programa>(`/config/programas/${idEfetivo}`)
      .then((dados) => {
        const estrutura_blocos = normalizarPrograma(dados).estrutura_blocos;
        setPrograma((atual) => (atual ? { ...atual, estrutura_blocos } : atual));
        // Mudança feita pelo backend, não pela pessoa: não conta como alteração pendente.
        setOriginal((anterior) => (anterior ? JSON.stringify({ ...JSON.parse(anterior), estrutura_blocos }) : anterior));
      })
      .catch(() => {});
    apiFetch<BibliotecaAudioItem[]>("/biblioteca-audio")
      .then(setVinhetas)
      .catch(() => {});
  }

  async function salvar(e: React.FormEvent) {
    e.preventDefault();
    if (!programa) return;
    if (criando && !radioConfigId) {
      setErro("Radialista não identificado — volte e tente de novo.");
      return;
    }
    setSalvando(true);
    setErro("");
    setMensagem("");
    try {
      const atualizado = criando
        ? await apiFetch<Programa>(`/config/radialistas/${radioConfigId}/programas`, {
            method: "POST",
            body: JSON.stringify(semCamposSistema(programa)),
          })
        : await apiFetch<Programa>(`/config/programas/${idEfetivo}`, {
            method: "PUT",
            body: JSON.stringify(semCamposSistema(programa)),
          });
      if (criando) {
        setIdCriado(atualizado.id);
        marcarVinhetasCriadas(atualizado.id);
      }
      // O relógio da hora tem rota própria (o PUT do programa ignora o campo): só chama se mudou.
      const relogio = programa.relogio_hora ?? null;
      const relogioOriginal = original ? (JSON.parse(original) as Programa).relogio_hora ?? null : null;
      let final = atualizado;
      let erroRelogio = "";
      if (JSON.stringify(relogio) !== JSON.stringify(relogioOriginal)) {
        try {
          final = await apiFetch<Programa>(`/config/programas/${atualizado.id}/relogio`, relogio
            ? { method: "PUT", body: JSON.stringify(relogio) }
            : { method: "DELETE" });
        } catch (err) {
          erroRelogio = err instanceof ApiError ? err.message : "erro ao salvar o relógio";
        }
      }
      const salvo = normalizarPrograma(final);
      if (erroRelogio) {
        // Mantém o relógio editado na tela (alteração pendente) para tentar de novo.
        setPrograma({ ...salvo, relogio_hora: relogio });
        setOriginal(JSON.stringify(salvo));
        setErro(`Programa salvo, mas o relógio não foi salvo: ${erroRelogio}`);
      } else {
        setPrograma(salvo);
        setOriginal(JSON.stringify(salvo));
        setMensagem(criando ? "Programa criado." : "Programa salvo.");
      }
      onSalvo?.(final);
    } catch (err) {
      setErro(err instanceof ApiError ? err.message : "Erro ao salvar");
    } finally {
      setSalvando(false);
    }
  }

  async function gerarComIA() {
    if ((!descricaoIA.trim() && !tipoRadioConta) || !radioConfigId) return;
    setGerandoIA(true);
    setErroIA("");
    try {
      const preview = await apiFetch<ProgramaIAPreview>(
        `/config/radialistas/${radioConfigId}/programas/gerar-ia/preview`,
        { method: "POST", body: JSON.stringify({ descricao: descricaoIA.trim() }) }
      );
      // Nada foi gravado ainda (ver Fase 2 do plano de melhoria) -- so preenche o formulario de
      // criacao com a proposta; o programa so' e' criado de verdade quando o usuario clicar em
      // "Salvar" mais abaixo, ja' com os ajustes que ele fizer na revisao.
      setPrograma(
        normalizarPrograma({
          id: 0,
          radio_config_id: radioConfigId,
          ...PROGRAMA_VAZIO,
          ...preview.programa,
        })
      );
      setIaAberto(false);
      setAvisosIA(preview.avisos);
      setMensagem(
        preview.campos_corrigidos.length > 0
          ? `Programa gerado com IA — os campos ${preview.campos_corrigidos.join(", ")} vieram com erro e usaram um valor padrão, revise-os. Nada foi salvo ainda.`
          : "Programa gerado com IA — revise e ajuste o que quiser, depois clique em Salvar."
      );
    } catch (err) {
      setErroIA(err instanceof ApiError ? err.message : "Erro ao gerar programa com IA");
    } finally {
      setGerandoIA(false);
    }
  }

  async function ajustarComIA() {
    if (!programa || !instrucaoAjuste.trim()) return;
    setAjustandoIA(true);
    setErroIA("");
    try {
      const preview = await apiFetch<ProgramaIAPreview>("/config/programas/gerar-ia/ajustar", {
        method: "POST",
        body: JSON.stringify({ instrucao: instrucaoAjuste.trim(), programa: semCamposSistema(programa) }),
      });
      // Ver Fase 7 do plano de melhoria -- ajuste tambem nao grava nada; so' atualiza o
      // formulario, o "Salvar" abaixo (criacao ou edicao) e' que persiste de verdade.
      setPrograma({ ...programa, ...normalizarPrograma({ ...programa, ...preview.programa }) });
      setAvisosIA(preview.avisos);
      setInstrucaoAjuste("");
      setMensagem(
        preview.campos_corrigidos.length > 0
          ? `Ajuste aplicado — os campos ${preview.campos_corrigidos.join(", ")} vieram com erro e usaram um valor padrão, revise-os. Nada foi salvo ainda.`
          : "Ajuste aplicado — revise e clique em Salvar pra confirmar."
      );
    } catch (err) {
      setErroIA(err instanceof ApiError ? err.message : "Erro ao ajustar com IA");
    } finally {
      setAjustandoIA(false);
    }
  }

  async function excluirPrograma() {
    if (!programa || idEfetivo === null) return;
    try {
      await apiFetch(`/config/programas/${idEfetivo}`, { method: "DELETE" });
      onExcluido?.();
    } catch (err) {
      setErro(err instanceof ApiError ? err.message : "Erro ao excluir programa");
    } finally {
      setConfirmandoExclusao(false);
    }
  }

  const alteracoesPendentes = programa !== null && original !== "" && JSON.stringify(programa) !== original;
  useAvisoAlteracoes(alteracoesPendentes);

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

  // Formato do programa (F6): o select mostra o id canônico (alias resolvido) e só grava quando o usuário
  // troca; um valor gravado fora do catálogo deste painel é avisado e preservado (D2).
  const formato = definicaoDoFormato(programa, formatos);
  const formatoLivre = formato.id === FORMATO_PADRAO;
  const valorFormatoGravado = (programa.perfil_programacao ?? "").trim();
  const formatoDesconhecido =
    valorFormatoGravado !== "" && valorFormatoGravado !== formato.id && !formato.aliases.includes(valorFormatoGravado);
  const presetSugerido = formato.relogio_padrao ? presetsRelogio.find((p) => p.id === formato.relogio_padrao) : undefined;
  const relogioSugeridoAplicado = programa.relogio_hora?.preset === formato.relogio_padrao;
  const linhasDoFormato: [string, string][] = [
    ["Promessa", formato.promessa],
    ["Conteúdo", formato.conteudo],
    ["Condução", formato.conducao],
    ["Unidade principal", formato.unidade_principal],
    ["Participação", formato.participacao],
    ["Temas que exigem revisão", formato.temas_revisao.join(", ")],
  ];

  return (
    <div className="bg-surface rounded-3xl border border-border-strong shadow-theme-xs p-6">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
        <h2 className="font-display text-base font-bold text-fg">{criando ? "Novo programa" : "Editar programa"}</h2>
        {!criando && (
          <button
            type="button"
            onClick={() => setConfirmandoExclusao(true)}
            className="text-xs font-medium text-laranja hover:text-laranja/80"
          >
            Excluir programa
          </button>
        )}
      </div>

      {criando && radioConfigId && (
        <div className="mb-4 rounded-xl border border-acento-claro/30 bg-acento/5 p-4">
          {!iaAberto ? (
            <div className="flex items-center justify-between gap-3">
              <p className="text-sm text-fg/70">Prefere começar com um rascunho pronto?</p>
              <button
                type="button"
                onClick={() => {
                  setErroIA("");
                  setDescricaoIA("");
                  setIaAberto(true);
                }}
                className="shrink-0 text-sm font-medium text-acento-claro hover:text-acento-dim"
              >
                ✨ Gerar com IA
              </button>
            </div>
          ) : (
            <div>
              <p className="text-sm text-fg/70 mb-3">
                Descreva o gênero, o tom e o horário do programa. A IA preenche tópicos, estrutura de blocos,
                músicas e todo o resto — depois é só revisar e ajustar.
              </p>
              {tipoRadioConta ? (
                <p className="text-xs font-medium text-acento-claro bg-acento/10 rounded-xl px-3 py-2 mb-3">
                  Baseado no perfil: {labelTipoRadioConta ?? tipoRadioConta}
                </p>
              ) : (
                <p className="text-xs text-fg/65 bg-fg/5 rounded-xl px-3 py-2 mb-3">
                  Nenhum tipo de rádio configurado — a IA vai depender só da descrição.{" "}
                  <Link href="/configuracoes" className="font-medium text-acento-claro hover:underline">
                    Configurar tipo de rádio →
                  </Link>
                </p>
              )}
              <textarea
                value={descricaoIA}
                onChange={(e) => setDescricaoIA(e.target.value)}
                disabled={gerandoIA}
                rows={3}
                aria-label="Descrição do programa (opcional)"
                placeholder="Ex.: programa noturno, mais calmo e romântico, foco em modão…"
                className={inputClass}
              />
              {erroIA && <p className="text-sm text-laranja mt-2">{erroIA}</p>}
              <div className="flex justify-end gap-3 mt-3">
                <button
                  type="button"
                  onClick={() => setIaAberto(false)}
                  disabled={gerandoIA}
                  className="rounded-xl px-4 py-2 text-sm font-medium text-fg/65 hover:text-fg disabled:opacity-60"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  onClick={gerarComIA}
                  disabled={gerandoIA || (!descricaoIA.trim() && !tipoRadioConta)}
                  className="rounded-xl bg-acento px-4 py-2 text-sm font-medium text-on-brand hover:bg-acento/90 disabled:opacity-60"
                >
                  {gerandoIA ? "Gerando…" : "Gerar"}
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      <div className="mb-4 flex flex-wrap gap-2">
        <input
          type="text"
          value={instrucaoAjuste}
          onChange={(e) => setInstrucaoAjuste(e.target.value)}
          disabled={ajustandoIA}
          aria-label="Ajustar com IA"
          placeholder="Ajustar com IA — ex.: mais sério, tira o bloco de notícia, começa às seis…"
          className="flex-1 min-w-[220px] rounded-xl border border-border-strong bg-bg px-3 py-2 text-sm text-fg placeholder:text-fg/65 focus:outline-none focus:border-acento-claro/50 focus:ring-2 focus:ring-acento-claro/20 disabled:opacity-60"
        />
        <button
          type="button"
          onClick={ajustarComIA}
          disabled={ajustandoIA || !instrucaoAjuste.trim()}
          className="rounded-xl border border-border-strong px-3 py-2 text-sm font-medium text-fg hover:bg-fg/10 disabled:opacity-60"
        >
          {ajustandoIA ? "Ajustando…" : "Ajustar"}
        </button>
      </div>

      {erro && (
        <div className="mb-4">
          <p className="text-sm text-laranja">{erro}</p>
          {erro.toLowerCase().includes("conflita") && (
            <p className="text-sm text-fg/65 mt-1">
              Ajuste o horário do programa mencionado acima (ou o dele mesmo) pra abrir espaço, ou escolha outro
              horário pra este aqui.
            </p>
          )}
        </div>
      )}
      {mensagem && <p className="text-sm text-ciano mb-4">{mensagem}</p>}
      {avisosIA.length > 0 && (
        <ul className="text-xs font-medium text-laranja bg-laranja/10 rounded-xl px-3 py-2 mb-4 list-disc list-inside space-y-0.5">
          {avisosIA.map((aviso, i) => (
            <li key={i}>{aviso}</li>
          ))}
        </ul>
      )}

      <form onSubmit={salvar} className="space-y-4">
        {radioPerfil && (
          <section aria-label="Identidade da rádio" className="rounded-xl border border-border-strong bg-bg/40 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-mono text-xs uppercase tracking-wide text-acento-claro">Identidade da rádio</h3>
              <Link href="/configuracoes" className="text-xs font-medium text-acento-claro hover:text-acento-dim">
                Editar em Configurações ↗
              </Link>
            </div>
            <p className="mt-2 text-sm font-medium text-fg">
              {radioPerfil.nome_radio || "Rádio sem nome"}
              {radioPerfil.frequencia ? ` · ${radioPerfil.frequencia}` : ""}
              {radioPerfil.cidade ? ` · ${radioPerfil.cidade}` : ""}
            </p>
            {radioPerfil.slogan && <p className="text-sm text-fg/65">{radioPerfil.slogan}</p>}
            <p className="mt-1 text-xs text-fg/65">
              Nome, slogan, cidade e frequência valem para todos os programas. O formato, a promessa e o público
              abaixo são só deste programa.
            </p>
          </section>
        )}

        <section aria-label="Identidade do programa" className="space-y-4">
          <h3 className="font-mono text-xs uppercase tracking-wide text-acento-claro">Identidade do programa</h3>
          <div>
            <label htmlFor="editarprogramaform-nome-do-programa" className={labelClass}>Nome do programa</label>
            <input
              id="editarprogramaform-nome-do-programa"
              className={inputClass}
              value={programa.nome}
              onChange={(e) => setPrograma({ ...programa, nome: e.target.value })}
            />
          </div>
          <div>
            <label htmlFor="editarprogramaform-sobre-o-programa" className={labelClass}>Sobre o programa</label>
            <textarea
              id="editarprogramaform-sobre-o-programa"
              rows={3}
              className={inputClass}
              value={programa.descricao}
              onChange={(e) => setPrograma({ ...programa, descricao: e.target.value })}
              placeholder="Do que se trata este programa: formato, proposta, público — dá mais contexto ao radialista além do tom e dos tópicos permitidos…"
            />
          </div>
          <div>
            <label htmlFor="perfil-programacao" className={labelClass}>Formato do programa</label>
            <select
              id="perfil-programacao"
              className={inputClass}
              value={formato.id}
              onChange={(e) => setPrograma({ ...programa, perfil_programacao: e.target.value })}
            >
              {formatosImplementados(formatos).map((f) => (
                <option key={f.id} value={f.id}>{f.nome}</option>
              ))}
            </select>
            {formatoDesconhecido && (
              <p className="mt-1 text-xs text-laranja">
                {`Formato gravado "${valorFormatoGravado}" ainda não está disponível neste painel; o ao vivo usa o padrão até você trocar.`}
              </p>
            )}
            <ul className="mt-2 space-y-1 text-sm text-fg/65">
              {linhasDoFormato.filter(([, texto]) => texto).map(([rotulo, texto]) => (
                <li key={rotulo}>
                  <span className="font-medium text-fg/80">{`${rotulo}: `}</span>
                  {texto}
                </li>
              ))}
            </ul>
          </div>
          <div>
            <label htmlFor="editarprogramaform-o-que-rende-conversa" className={labelClass}>O que rende conversa aqui</label>
            <textarea
              id="editarprogramaform-o-que-rende-conversa"
              className={inputClass}
              rows={2}
              placeholder="Ex.: trabalhador rural que sai de casa às cinco, ouve rádio indo pro serviço"
              value={programa.publico_alvo ?? ""}
              onChange={(e) => setPrograma({ ...programa, publico_alvo: e.target.value })}
            />
            <p className="mt-1 text-xs text-fg/65">
              Texto livre descrevendo quem de fato ouve este programa — entra na identidade do programa no ao vivo
              e alimenta o banco de assuntos (ver Pauta do dia mais abaixo). Opcional: vazio, o sistema deriva um
              briefing a partir de horário, gênero musical, cidade e pedido do público.
            </p>
          </div>
        </section>
        <DescobertaFontesPrograma key={idEfetivo ?? "novo"} programa={programa} criando={criando} nomeRadio={nomeRadio}
          suspenso={gerandoIA || ajustandoIA || salvando}
          onAplicar={aplicarFontes} onBusy={setBuscandoFontes} />

        <hr className="border-border" />
        <h3 className="font-mono text-xs uppercase tracking-wide text-acento-claro">No ar</h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor="editarprogramaform-horario-de-inicio" className={labelClass}>Horário de início</label>
            <input
              id="editarprogramaform-horario-de-inicio"
              type="time"
              className={inputClass}
              value={programa.horario_inicio.slice(0, 5)}
              onChange={(e) => setPrograma({ ...programa, horario_inicio: `${e.target.value}:00` })}
            />
          </div>
          <div>
            <label htmlFor="editarprogramaform-horario-de-fim" className={labelClass}>Horário de fim</label>
            <input
              id="editarprogramaform-horario-de-fim"
              type="time"
              className={inputClass}
              value={programa.horario_fim.slice(0, 5)}
              onChange={(e) => setPrograma({ ...programa, horario_fim: `${e.target.value}:00` })}
            />
          </div>
        </div>
        <div>
          <label className={labelClass}>Recorrência</label>
          <div className="flex gap-1.5 mb-3">
            <button
              type="button"
              onClick={() => setPrograma({ ...programa, data_especifica: null })}
              className={`rounded-full px-3 py-1 text-xs font-medium border ${
                !programa.data_especifica
                  ? "bg-brand-500 text-on-brand border-brand-500"
                  : "bg-transparent text-fg/65 border-border-strong"
              }`}
            >
              Recorrente
            </button>
            <button
              type="button"
              onClick={() =>
                setPrograma({
                  ...programa,
                  data_especifica: programa.data_especifica ?? new Date().toISOString().slice(0, 10),
                })
              }
              className={`rounded-full px-3 py-1 text-xs font-medium border ${
                programa.data_especifica
                  ? "bg-brand-500 text-on-brand border-brand-500"
                  : "bg-transparent text-fg/65 border-border-strong"
              }`}
            >
              Avulso (um dia só)
            </button>
          </div>

          {programa.data_especifica ? (
            <div>
              <label htmlFor="editarprogramaform-data" className={labelClass}>Data</label>
              <input
                id="editarprogramaform-data"
                type="date"
                className={inputClass}
                value={programa.data_especifica}
                onChange={(e) => setPrograma({ ...programa, data_especifica: e.target.value })}
              />
              <p className="text-xs text-fg/65 mt-1">Programa avulso: vai ao ar só nessa data.</p>
            </div>
          ) : (
            <div>
              <div className="flex flex-wrap gap-1.5 mb-1">
                {DIAS_SEMANA_LABEL.map((label, dia) => (
                  <button
                    key={label}
                    type="button"
                    onClick={() => setPrograma({ ...programa, dias_semana: alternarDia(programa.dias_semana, dia) })}
                    className={`rounded-full px-3 py-1 text-xs font-medium border ${
                      programa.dias_semana.includes(dia)
                        ? "bg-brand-500 text-on-brand border-brand-500"
                        : "bg-transparent text-fg/65 border-border-strong"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <p className={`text-xs ${programa.dias_semana.length === 0 ? "font-medium text-laranja" : "text-fg/65"}`}>
                  {programa.dias_semana.length === 0
                    ? "Nenhum dia marcado: o programa vai ao ar todos os dias."
                    : "Sem nenhum dia marcado, o programa vai ao ar todos os dias."}
                </p>
                {programa.dias_semana.length !== 7 && (
                  <button
                    type="button"
                    onClick={() => setPrograma({ ...programa, dias_semana: [0, 1, 2, 3, 4, 5, 6] })}
                    className="text-xs font-medium text-acento-claro underline hover:text-acento-dim"
                  >
                    Marcar todos
                  </button>
                )}
              </div>
            </div>
          )}
        </div>
        <label className="inline-flex items-center gap-2 text-sm font-medium text-fg/80">
          <input
            type="checkbox"
            checked={programa.ativo}
            onChange={(e) => setPrograma({ ...programa, ativo: e.target.checked })}
            className="h-4 w-4 rounded border-border-strong bg-bg text-acento-claro focus:ring-acento-claro/40"
          />
          Programa ativo
        </label>

        {!criando && idEfetivo !== null && (
          <>
            <hr className="border-border" />
            <h3 className="font-mono text-xs uppercase tracking-wide text-acento-claro">Radialistas</h3>
            <RadialistasProgramaSection programaId={idEfetivo} />
            <hr className="border-border" />
            <PecasReservaSection programaId={idEfetivo} />
            <hr className="border-border" />
            <FalasRevisaoPanel programaId={idEfetivo} />
            <hr className="border-border" />
            <CortesProgramaPanel programaId={idEfetivo} />
            <hr className="border-border" />
            <RelatorioProgramaPanel programaId={idEfetivo} />
          </>
        )}

        <hr className="border-border" />
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-mono text-xs uppercase tracking-wide text-acento-claro">Roteiro do programa</h3>
          <Link
            href="/vinhetagem"
            target="_blank"
            className="text-xs font-medium text-acento-claro hover:text-acento-dim"
          >
            Gerenciar vinhetagem ↗
          </Link>
        </div>

        <div>
          <label htmlFor="perfil" className={labelClass}>Perfil do programa</label>
          <select
            id="perfil"
            className={inputClass}
            value={programa.perfil ?? "musical"}
            onChange={(e) => {
              const perfil = e.target.value as Programa["perfil"];
              setPrograma({ ...programa, perfil, ...(perfil === "esportivo" ? {
                pode_pesquisar: true,
                tipos_noticias: [...new Set([...programa.tipos_noticias, "esportes"])],
                dose_noticia: programa.dose_noticia === "nenhuma" ? "jornalistica" as const : programa.dose_noticia,
                perfil_programacao: "padrao" as const,
                estrutura_blocos: programa.estrutura_blocos.length ? programa.estrutura_blocos
                  : ["abertura", "noticia", "comentario", "giro", "encerramento"],
              } : {}) });
            }}
          >
            <option value="musical">Musical</option>
            <option value="jornalismo">Jornalismo</option>
            <option value="esportivo">Esportivo</option>
            <option value="variedades">Variedades</option>
            <option value="religioso">Religioso</option>
            <option value="comunitario">Comunitário</option>
          </select>
          <p className="mt-1 text-xs text-fg/65">
            {programa.perfil === "esportivo"
              ? "A IA pesquisa notícias, resultados e classificação nas fontes do programa e prepara as falas durante o ao vivo."
              : "Orienta o preenchimento inicial (roteiro sugerido, dosagem de notícia) — você continua livre pra editar tudo manualmente depois."}
          </p>
          {programa.perfil === "jornalismo" && (
            <button
              type="button"
              className="mt-2 font-medium text-acento-claro hover:text-acento-dim text-sm"
              onClick={() => setPrograma({
                ...programa,
                estrutura_blocos: [...ROTEIRO_JORNALISMO],
                dose_noticia: "jornalistica",
                pode_pesquisar: true,
              })}
            >
              Usar estrutura de jornalismo sugerida
            </button>
          )}
        </div>

        <RelogioHoraEditor
          programaId={idEfetivo}
          valor={programa.relogio_hora ?? null}
          presets={presetsRelogio}
          onChange={(relogio) => setPrograma({ ...programa, relogio_hora: relogio })}
          janelaSegundos={janelaSegundos(programa.horario_inicio, programa.horario_fim)}
          semFonteNoticia={
            programa.dose_noticia === "nenhuma"
            || !(programa.pode_pesquisar || programa.tipos_noticias.length > 0 || programa.fontes_noticias.length > 0)
          }
        />
        {presetSugerido && !relogioSugeridoAplicado && (
          <p className="text-sm text-fg/65">
            {`O formato ${formato.nome} sugere o relógio ${presetSugerido.id} (${presetSugerido.nome}); ele nunca é aplicado sozinho. `}
            <button
              type="button"
              className="font-medium text-acento-claro hover:text-acento-dim"
              onClick={() => setPrograma({
                ...programa,
                relogio_hora: {
                  ...(JSON.parse(JSON.stringify(presetSugerido.relogio)) as RelogioHora),
                  em_feriado: programa.relogio_hora?.em_feriado ?? presetSugerido.relogio.em_feriado,
                },
              })}
            >
              {`Usar relógio sugerido (${presetSugerido.id})`}
            </button>
          </p>
        )}

        {!formatoLivre && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-fg/65">
            <button
              type="button"
              className="font-medium text-acento-claro hover:text-acento-dim"
              onClick={() => setPrograma({
                ...programa,
                estrutura_blocos: [...formato.roteiro_padrao],
                ia_pode_adicionar_blocos: formato.ia_pode_adicionar_blocos && programa.ia_pode_adicionar_blocos,
              })}
            >
              Usar sequência sugerida
            </button>
            <span>{`Sequência do formato ${formato.nome}: ${formato.roteiro_padrao.map((b) => rotuloBloco(b)).join(" → ")}`}</span>
          </div>
        )}

        {criando ? (
          <RoteiroBlocosEditor
            blocos={programa.estrutura_blocos}
            onChange={(blocos) => setPrograma({ ...programa, estrutura_blocos: blocos })}
            patrocinadores={patrocinadores}
            vinhetas={vinhetas}
            categorias={categorias}
            janelaSegundos={janelaSegundos(programa.horario_inicio, programa.horario_fim)}
          />
        ) : (
          <div className="rounded-xl border border-border-strong bg-bg/40 p-4">
            {programa.estrutura_blocos.length > 0 ? (
              <ol className="flex flex-wrap items-center gap-1.5 mb-3">
                {programa.estrutura_blocos.map((bloco, i) => {
                  const cor = CORES_BLOCO[kindDoBloco(bloco)];
                  return (
                    <li key={`${bloco}-${i}`} className="flex items-center gap-1.5">
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-acento/10 text-acento-claro border border-acento-claro/25 px-2.5 py-0.5 text-sm">
                        <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${cor.dot}`} />
                        {rotuloBloco(
                          bloco,
                          Object.fromEntries(patrocinadores.map((p) => [p.id, p.nome])),
                          Object.fromEntries(vinhetas.map((v) => [v.id, v.nome]))
                        )}
                      </span>
                      {i < programa.estrutura_blocos.length - 1 && <span className="text-fg/25 text-xs">→</span>}
                    </li>
                  );
                })}
              </ol>
            ) : (
              <p className="text-sm text-fg/65 mb-3">
                {formatoLivre
                  ? "Nenhum bloco montado ainda — o programa não tem roteiro definido."
                  : `O programa usará a sequência sugerida do formato ${formato.nome}.`}
              </p>
            )}
            <Link
              href={`/radialista/${programa.radio_config_id}/programas/${idEfetivo}/grade`}
              className="inline-flex items-center gap-1 text-sm font-medium text-acento-claro hover:text-acento-dim"
            >
              {programa.estrutura_blocos.length > 0 ? "Editar sequência do programa" : "Montar sequência do programa"} ↗
            </Link>
          </div>
        )}

        {!criando && idEfetivo !== null && (
          <div>
            <h4 className="mb-2 font-mono text-xs uppercase tracking-wide text-acento-claro">Vinhetas deste programa</h4>
            <VinhetasProgramaSection programaId={idEfetivo} onEstruturaMudou={recarregarEstrutura} />
          </div>
        )}

        <QuadrosFixosInput
          quadros={programa.quadros_fixos}
          onChange={(quadros_fixos) => setPrograma({ ...programa, quadros_fixos })}
        />

        <label className="inline-flex items-center gap-2 text-sm font-medium text-fg/80">
          <input
            type="checkbox"
            checked={formato.ia_pode_adicionar_blocos && programa.ia_pode_adicionar_blocos}
            disabled={!formato.ia_pode_adicionar_blocos}
            onChange={(e) => setPrograma({ ...programa, ia_pode_adicionar_blocos: e.target.checked })}
            className="h-4 w-4 rounded border-border-strong bg-bg text-acento-claro focus:ring-acento-claro/40"
          />
          {formato.ia_pode_adicionar_blocos
            ? "IA pode inserir blocos extras entre os da sequência"
            : `O formato ${formato.nome} segue a sequência sem inserir comentários extras`}
        </label>

        <hr className="border-border" />
        <h3 className="font-mono text-xs uppercase tracking-wide text-acento-claro">Jeito de falar e conteúdo</h3>
        <div>
          <label htmlFor="editarprogramaform-tom-de-voz" className={labelClass}>Tom do programa</label>
          <textarea
            id="editarprogramaform-tom-de-voz"
            className={inputClass}
            rows={3}
            value={programa.tom}
            onChange={(e) => setPrograma({ ...programa, tom: e.target.value })}
          />
        </div>
        <PersonaPrograma
          key={`persona-${programa.id || "novo"}`}
          persona={programa.persona ?? null}
          onChange={(persona) => setPrograma({ ...programa, persona })}
        />
        <TagInput
          label="Tópicos permitidos"
          tags={programa.topicos_permitidos}
          onChange={(tags) => setPrograma({ ...programa, topicos_permitidos: tags })}
        />
        <TagInput
          label="Tópicos proibidos"
          tags={programa.topicos_proibidos}
          onChange={(tags) => setPrograma({ ...programa, topicos_proibidos: tags })}
        />
        <div>
          <label htmlFor="editarprogramaform-mensagem-de-saudacao" className={labelClass}>Mensagem de saudação</label>
          <input
            id="editarprogramaform-mensagem-de-saudacao"
            className={inputClass}
            value={programa.mensagem_saudacao}
            onChange={(e) => setPrograma({ ...programa, mensagem_saudacao: e.target.value })}
          />
        </div>
        <div>
          <label htmlFor="editarprogramaform-mensagem-de-recusa" className={labelClass}>Mensagem de recusa</label>
          <input
            id="editarprogramaform-mensagem-de-recusa"
            className={inputClass}
            value={programa.mensagem_recusa}
            onChange={(e) => setPrograma({ ...programa, mensagem_recusa: e.target.value })}
          />
        </div>
        <div>
          <label htmlFor="editarprogramaform-limite-de-mensagens-por" className={labelClass}>Limite de mensagens por hora</label>
          <input
            id="editarprogramaform-limite-de-mensagens-por"
            type="number"
            min={1}
            className={inputClass}
            value={programa.limite_mensagens_hora}
            onChange={(e) => setPrograma({ ...programa, limite_mensagens_hora: Number(e.target.value) })}
          />
        </div>

        <hr className="border-border" />
        <details className="group">
          <summary className="flex items-center justify-between cursor-pointer list-none py-1 [&::-webkit-details-marker]:hidden">
            <span className="font-mono text-xs uppercase tracking-wide text-acento-claro">
              Músicas <span className="text-fg/65 normal-case font-sans">— opcional, ajusta o que a IA toca</span>
            </span>
            <span className="text-fg/65 transition-transform group-open:rotate-90">›</span>
          </summary>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 mt-3">
            <TagInput
              label="Gêneros permitidos"
              tags={programa.generos_musicais}
              onChange={(tags) => setPrograma({ ...programa, generos_musicais: tags })}
            />
            <TagInput
              label="Músicas ou artistas preferidos"
              tags={programa.musicas_permitidas}
              onChange={(tags) => setPrograma({ ...programa, musicas_permitidas: tags })}
            />
            <TagInput
              label="Músicas ou artistas bloqueados"
              tags={programa.musicas_bloqueadas}
              onChange={(tags) => setPrograma({ ...programa, musicas_bloqueadas: tags })}
            />
            <div>
              <label htmlFor="editarprogramaform-busca-de-musicas" className={labelClass}>Busca de músicas</label>
              <textarea
                id="editarprogramaform-busca-de-musicas"
                className={inputClass}
                rows={5}
                placeholder="Ex.: sertanejo raiz e universitário dos anos 2000 até hoje, evitar remixes eletrônicos"
                value={programa.criterios_busca_musicas}
                onChange={(e) => setPrograma({ ...programa, criterios_busca_musicas: e.target.value })}
              />
            </div>
            <div>
              <label htmlFor="editarprogramaform-musica-de-fundo-enquanto" className={labelClass}>Música de fundo (enquanto o radialista fala)</label>
              <input
                id="editarprogramaform-musica-de-fundo-enquanto"
                type="text"
                className={inputClass}
                placeholder="Ex.: Lofi Chill Beats - Instrumental. Vazio = sorteia pelo gênero"
                value={programa.musica_fundo_escolhida}
                onChange={(e) => setPrograma({ ...programa, musica_fundo_escolhida: e.target.value })}
              />
              <p className="text-xs text-fg/65 mt-1">Escreva arquivo:synthwave para usar a cama própria da Locufy, sem depender do YouTube.</p>
            </div>
          </div>
        </details>

        <hr className="border-border" />
        <details className="group">
          <summary className="flex items-center justify-between cursor-pointer list-none py-1 [&::-webkit-details-marker]:hidden">
            <span className="font-mono text-xs uppercase tracking-wide text-acento-claro">
              Assuntos e notícias <span className="text-fg/65 normal-case font-sans">— opcional</span>
            </span>
            <span className="text-fg/65 transition-transform group-open:rotate-90">›</span>
          </summary>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 mt-3">
            <TagInput
              label="Assuntos do ao vivo"
              tags={programa.assuntos_ao_vivo}
              onChange={(tags) => setPrograma({ ...programa, assuntos_ao_vivo: tags })}
            />
            <TagInput
              label="Tipos de notícias"
              tags={programa.tipos_noticias}
              onChange={(tags) => setPrograma({ ...programa, tipos_noticias: tags })}
            />
            <TagInput
              label="Links das fontes de notícias deste programa"
              links
              tags={programa.fontes_noticias}
              onChange={(tags) => setPrograma({ ...programa, fontes_noticias: tags })}
            />
            <div>
              <label htmlFor="dose-noticia" className={labelClass}>Dosagem de notícia</label>
              <select
                id="dose-noticia"
                className={inputClass}
                value={programa.dose_noticia ?? "jornalistica"}
                onChange={(e) => setPrograma({ ...programa, dose_noticia: e.target.value as Programa["dose_noticia"] })}
              >
                <option value="nenhuma">Nenhuma — sem notícia neste programa</option>
                <option value="pitada">Pitada — raríssima, prioriza serviço/agenda leve</option>
                <option value="equilibrada">Equilibrada — alguma notícia, sem virar jornal</option>
                <option value="jornalistica">Jornalística — sem restrição de pauta</option>
              </select>
            </div>
            <div>
              <label htmlFor="densidade-assunto" className={labelClass}>Densidade do assunto</label>
              <select
                id="densidade-assunto"
                className={inputClass}
                value={programa.densidade_assunto ?? "leve"}
                onChange={(e) => setPrograma({ ...programa, densidade_assunto: e.target.value as Programa["densidade_assunto"] })}
              >
                <option value="leve">Leve — papo solto, só usa a pauta quando render natural</option>
                <option value="equilibrada">Equilibrada — alterna papo livre e assunto com fato</option>
                <option value="informado">Informado — prioriza assunto com fato sobre papo sem pauta</option>
              </select>
            </div>
          </div>
          <p className="mb-3 text-xs text-fg/65">
            Para apresentar notícias, inclua um bloco de notícia/escalada/giro/serviço/plantão no
            roteiro e ative “Pode pesquisar” abaixo. Notícia de verdade vem das fontes com feed RSS
            cadastradas abaixo; sem pauta apurada, o sistema busca fontes indicadas aqui como
            reforço.
          </p>
          <div className="mb-4">
            <label className={labelClass}>
              Fontes de notícia (feed RSS, compartilhadas por toda a rádio — não só este programa)
            </label>
            <FontesNoticiaSection />
          </div>
          <FeriadosMunicipaisInput
            feriados={programa.feriados_municipais}
            onChange={(feriados_municipais) => setPrograma({ ...programa, feriados_municipais })}
          />
          {!criando && idEfetivo !== null && (
            <div className="mt-4">
              <h4 className="mb-2 font-mono text-xs uppercase tracking-wide text-acento-claro">Pauta do dia</h4>
              <PautaDoDiaSection programaId={idEfetivo} />
            </div>
          )}
        </details>

        <hr className="border-border" />
        <details className="group">
          <summary className="flex items-center justify-between cursor-pointer list-none py-1 [&::-webkit-details-marker]:hidden">
            <span className="font-mono text-xs uppercase tracking-wide text-acento-claro">
              Pesquisa externa <span className="text-fg/65 normal-case font-sans">— opcional</span>
            </span>
            <span className="text-fg/65 transition-transform group-open:rotate-90">›</span>
          </summary>
          <label className="inline-flex items-center gap-2 text-sm font-medium text-fg/80 mt-3 mb-1">
            <input
              type="checkbox"
              checked={programa.pode_pesquisar}
              onChange={(e) => setPrograma({ ...programa, pode_pesquisar: e.target.checked })}
              className="h-4 w-4 rounded border-border-strong bg-bg text-acento-claro focus:ring-acento-claro/40"
            />
            Pode pesquisar
          </label>
          <p className="mb-3 text-xs text-fg/65">
            Busca notícias recentes antes dos blocos de notícia e comentário, usando a cidade e os temas do programa.
            As fontes de notícias têm prioridade; se estiverem vazias, serão usadas as fontes de pesquisa.
            Sem fontes cadastradas, a busca usa fontes públicas. Os links consultados aparecem no histórico do ao vivo.
          </p>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4">
            <TagInput
              label="Onde pode pesquisar"
              links
              tags={programa.fontes_pesquisa}
              onChange={(tags) => setPrograma({ ...programa, fontes_pesquisa: tags })}
            />
            <div>
              <label htmlFor="editarprogramaform-regras-de-pesquisa" className={labelClass}>Regras de pesquisa</label>
              <textarea
                id="editarprogramaform-regras-de-pesquisa"
                className={inputClass}
                rows={5}
                placeholder="Ex.: buscar só em fontes de notícia locais, resumir em até 2 frases, sem opinião"
                value={programa.instrucoes_pesquisa}
                onChange={(e) => setPrograma({ ...programa, instrucoes_pesquisa: e.target.value })}
              />
            </div>
          </div>
        </details>

        <div className="sticky bottom-0 z-10 -mx-6 -mb-6 flex flex-wrap items-center gap-3 rounded-b-3xl border-t border-border bg-surface/95 px-6 py-3 backdrop-blur">
          <button
            type="submit"
            disabled={salvando || buscandoFontes}
            className="rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-medium text-on-brand hover:bg-brand-600 disabled:opacity-60 disabled:cursor-not-allowed"
          >
            {salvando ? "Salvando…" : buscandoFontes ? "Buscando fontes…" : criando ? "Criar programa" : "Salvar programa"}
          </button>
          {alteracoesPendentes && <span className="text-xs text-laranja">Alterações não salvas</span>}
          {mensagem && !alteracoesPendentes && <span role="status" className="text-xs text-ciano">{mensagem}</span>}
        </div>
      </form>

      <ConfirmDialog
        open={confirmandoExclusao}
        title="Excluir programa"
        mensagem={`Excluir o programa "${programa.nome}"? Essa ação não pode ser desfeita.`}
        onConfirmar={excluirPrograma}
        onCancelar={() => setConfirmandoExclusao(false)}
      />
    </div>
  );
}
