"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import AppShell from "../../components/AppShell";
import Modal from "../../components/Modal";
import ConfirmDialog from "../../components/ConfirmDialog";
import VoiceSelect from "../../components/VoiceSelect";
import AudioDropzone from "../../components/AudioDropzone";
import InserirNaProgramacaoModal from "../../components/InserirNaProgramacaoModal";
import { apiFetch, apiFetchForm, apiFetchBlob, ApiError } from "../../lib/api";
import {
  ACCEPT_AUDIO,
  BibliotecaAudioItem,
  ItemInsercaoProgramacao,
  PAPEIS_VINHETA_OPCOES,
  PapelVinheta,
  ROTULO_PAPEL_VINHETA,
  UsoVinheta,
  dadosFormPatrocinadoresLote,
  dadosFormVinheta,
  dadosFormVinhetaLote,
  formatarDuracao,
  inferirPapelPorCategoria,
  temAudio,
  validarArquivosAudio,
} from "../../lib/bibliotecaAudio";
import { CategoriaVinheta, Patrocinador, Radialista } from "../../lib/types";
import { LocufySpin } from "../../components/LocufyLogo";

const inputClass =
  "w-full rounded-xl border border-border-strong bg-bg px-3 py-2 text-sm text-fg placeholder:text-fg/65 focus:outline-none focus:border-acento-claro/50 focus:ring-2 focus:ring-acento-claro/20";
const labelClass = "block text-sm font-medium text-fg/80 mb-1.5";

type FormCategoria = { id: number | null; nome: string; tipo: "biblioteca" | "propaganda" };

// Uma "inserção" e' uma vinheta (audio pro cartwall) ou uma propaganda (texto lido pelo
// locutor ou audio pronto de patrocinador) -- pro operador e' so' um item dentro da
// categoria; a distincao de tipo so aparece dentro do formulario.
type FormInsercao = {
  tipo: "biblioteca" | "propaganda";
  id: number | null;
  nome: string;
  categoria_id: number | null;
  ativo: boolean;
  arquivos: File[];
  cor: string;
  ordem: number;
  tipo_conteudo: "texto" | "audio";
  texto: string;
  voz_id: string | null;
  uso: UsoVinheta;
  papel: PapelVinheta;
};

function novaInsercaoVazia(
  tipo: "biblioteca" | "propaganda",
  categoriaId: number | null,
  nomeCategoria?: string | null
): FormInsercao {
  return {
    tipo,
    id: null,
    nome: "",
    categoria_id: categoriaId,
    ativo: true,
    arquivos: [],
    cor: "",
    ordem: 0,
    tipo_conteudo: tipo === "propaganda" ? "audio" : "texto",
    texto: "",
    voz_id: null,
    uso: "generica",
    papel: inferirPapelPorCategoria(nomeCategoria),
  };
}

const ITENS_POR_PAGINA = 8;

function chaveCategoria(categoriaId: number | null): string {
  return categoriaId === null ? "sem-categoria" : String(categoriaId);
}

function SeletorCategoria({
  categorias,
  tipo,
  value,
  onChange,
}: {
  categorias: CategoriaVinheta[];
  tipo: "biblioteca" | "propaganda";
  value: number | null;
  onChange: (categoriaId: number | null) => void;
}) {
  const opcoes = categorias.filter((c) => c.tipo === tipo);
  return (
    <select
      aria-label="Categoria"
      value={value ?? ""}
      onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}
      className={inputClass}
    >
      <option value="">Sem categoria</option>
      {opcoes.map((categoria) => (
        <option key={categoria.id} value={categoria.id}>
          {categoria.nome}
        </option>
      ))}
    </select>
  );
}

export default function VinhetagemPage() {
  const [categorias, setCategorias] = useState<CategoriaVinheta[]>([]);
  const [vinhetas, setVinhetas] = useState<BibliotecaAudioItem[]>([]);
  const [propagandas, setPropagandas] = useState<Patrocinador[]>([]);
  const [radialistas, setRadialistas] = useState<Radialista[]>([]);
  const [carregando, setCarregando] = useState(true);
  const [erro, setErro] = useState("");
  const [salvando, setSalvando] = useState(false);
  const [tocandoId, setTocandoId] = useState<number | null>(null);

  const [filtros, setFiltros] = useState<Record<string, string>>({});
  const [paginas, setPaginas] = useState<Record<string, number>>({});

  const [formCategoria, setFormCategoria] = useState<FormCategoria | null>(null);
  const [paraExcluirCategoria, setParaExcluirCategoria] = useState<CategoriaVinheta | null>(null);
  const [formInsercao, setFormInsercao] = useState<FormInsercao | null>(null);
  const [paraExcluirInsercao, setParaExcluirInsercao] = useState<
    { tipo: "biblioteca"; item: BibliotecaAudioItem } | { tipo: "propaganda"; item: Patrocinador } | null
  >(null);
  const [categoriaArrastando, setCategoriaArrastando] = useState<string | null>(null);
  const [enviandoCategoria, setEnviandoCategoria] = useState<{ chave: string; quantidade: number } | null>(null);
  const [bannerImportacao, setBannerImportacao] = useState<{
    mensagem: string;
    aviso?: string;
    itens: ItemInsercaoProgramacao[];
  } | null>(null);
  const [itensParaProgramacao, setItensParaProgramacao] = useState<ItemInsercaoProgramacao[] | null>(null);
  const [avisoSucesso, setAvisoSucesso] = useState("");
  const inputsLoteRef = useRef<Record<string, HTMLInputElement | null>>({});

  function carregar() {
    setCarregando(true);
    setErro("");
    Promise.all([
      apiFetch<CategoriaVinheta[]>("/categorias-vinheta"),
      apiFetch<BibliotecaAudioItem[]>("/biblioteca-audio"),
      apiFetch<Patrocinador[]>("/patrocinadores"),
    ])
      .then(([c, v, p]) => {
        setCategorias(c);
        setVinhetas(v);
        setPropagandas(p);
      })
      .catch((err) => setErro(err instanceof ApiError ? err.message : "Erro ao carregar vinhetagem"))
      .finally(() => setCarregando(false));
    apiFetch<Radialista[]>("/config/radialistas")
      .then(setRadialistas)
      .catch(() => setRadialistas([]));
  }

  useEffect(() => {
    carregar();
  }, []);

  // --- Categorias ---

  async function salvarCategoria(e: React.FormEvent) {
    e.preventDefault();
    if (!formCategoria) return;
    setSalvando(true);
    setErro("");
    try {
      if (formCategoria.id === null) {
        await apiFetch<CategoriaVinheta>("/categorias-vinheta", {
          method: "POST",
          body: JSON.stringify({ nome: formCategoria.nome, tipo: formCategoria.tipo }),
        });
      } else {
        await apiFetch<CategoriaVinheta>(`/categorias-vinheta/${formCategoria.id}`, {
          method: "PUT",
          body: JSON.stringify({ nome: formCategoria.nome, tipo: formCategoria.tipo }),
        });
      }
      setFormCategoria(null);
      carregar();
    } catch (err) {
      setErro(err instanceof ApiError ? err.message : "Erro ao salvar categoria");
    } finally {
      setSalvando(false);
    }
  }

  async function excluirCategoria(categoria: CategoriaVinheta) {
    try {
      await apiFetch(`/categorias-vinheta/${categoria.id}`, { method: "DELETE" });
      carregar();
    } catch (err) {
      setErro(err instanceof ApiError ? err.message : "Erro ao excluir categoria");
    } finally {
      setParaExcluirCategoria(null);
    }
  }

  // --- Inserções (vinheta ou propaganda) ---

  async function tocarVinheta(item: BibliotecaAudioItem) {
    try {
      setTocandoId(item.id);
      const blob = await apiFetchBlob(`/biblioteca-audio/${item.id}/audio`);
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audio.onended = () => {
        setTocandoId((atual) => (atual === item.id ? null : atual));
        URL.revokeObjectURL(url);
      };
      audio.play();
    } catch (err) {
      setErro(err instanceof ApiError ? err.message : "Erro ao tocar áudio");
      setTocandoId(null);
    }
  }

  function editarVinheta(item: BibliotecaAudioItem) {
    const nomeCategoria = categorias.find((c) => c.id === item.categoria_id)?.nome;
    setFormInsercao({
      tipo: "biblioteca",
      id: item.id,
      nome: item.nome,
      categoria_id: item.categoria_id,
      ativo: item.ativo,
      arquivos: [],
      cor: item.cor ?? "",
      ordem: item.ordem,
      tipo_conteudo: "texto",
      texto: "",
      voz_id: null,
      uso: item.uso ?? "generica",
      papel: item.papel ?? inferirPapelPorCategoria(nomeCategoria),
    });
  }

  function editarPropaganda(p: Patrocinador) {
    setFormInsercao({
      tipo: "propaganda",
      id: p.id,
      nome: p.nome,
      categoria_id: p.categoria_id,
      ativo: p.ativo,
      arquivos: [],
      cor: "",
      ordem: 0,
      tipo_conteudo: p.tipo_conteudo,
      texto: p.texto ?? "",
      voz_id: p.voz_id ?? null,
      uso: "generica",
      papel: "passagem",
    });
  }

  async function importarEmLoteNaCategoria(
    categoria: { id: number | null; nome: string; tipo: "biblioteca" | "propaganda" },
    listaArquivos: FileList | File[]
  ) {
    const arquivos = Array.from(listaArquivos);
    if (arquivos.length === 0) return;

    const { validos, rejeitados } = validarArquivosAudio(arquivos);
    const resumoRejeitados =
      rejeitados.length > 0
        ? `Ignorados: ${rejeitados.map((r) => `${r.arquivo.name} (${r.motivo})`).join(", ")}`
        : undefined;

    if (validos.length === 0) {
      setErro(resumoRejeitados ?? "Nenhum arquivo de áudio válido selecionado.");
      return;
    }

    const chave = chaveCategoria(categoria.id);
    setErro("");
    setAvisoSucesso("");
    setEnviandoCategoria({ chave, quantidade: validos.length });

    try {
      let itensCriados: ItemInsercaoProgramacao[];
      if (categoria.tipo === "biblioteca") {
        const dados = dadosFormVinhetaLote(validos, { categoria_id: categoria.id });
        const criados = await apiFetchForm<BibliotecaAudioItem[]>("/biblioteca-audio", dados, "POST");
        itensCriados = criados.map((item) => ({
          bloco: `vinheta:${item.id}`,
          nome: item.nome,
          tipo: "biblioteca",
          papel: item.papel ?? inferirPapelPorCategoria(categoria.nome),
        }));
      } else {
        const dados = dadosFormPatrocinadoresLote(validos, categoria.id);
        const criados = await apiFetchForm<Patrocinador[]>("/patrocinadores/lote", dados, "POST");
        itensCriados = criados.map((item) => ({
          bloco: `patrocinador:${item.id}`,
          nome: item.nome,
          tipo: "propaganda",
        }));
      }

      setBannerImportacao({
        mensagem: `${itensCriados.length} áudio${itensCriados.length === 1 ? "" : "s"} importado${
          itensCriados.length === 1 ? "" : "s"
        } em "${categoria.nome}".`,
        aviso: resumoRejeitados,
        itens: itensCriados,
      });
      carregar();
    } catch (err) {
      setErro(err instanceof ApiError ? err.message : "Erro ao importar áudios em lote");
    } finally {
      setEnviandoCategoria(null);
    }
  }

  async function salvarInsercao(e: React.FormEvent) {
    e.preventDefault();
    if (!formInsercao) return;
    setSalvando(true);
    setErro("");
    setAvisoSucesso("");

    const nomeCategoria =
      categorias.find((c) => c.id === formInsercao.categoria_id)?.nome ?? "Sem categoria";

    try {
      let novosItens: ItemInsercaoProgramacao[] = [];

      if (formInsercao.tipo === "biblioteca") {
        if (formInsercao.id === null) {
          if (formInsercao.arquivos.length === 0) {
            throw new ApiError(400, "Selecione ao menos um arquivo de áudio");
          }
          const { validos, rejeitados } = validarArquivosAudio(formInsercao.arquivos);
          if (rejeitados.length > 0) {
            throw new ApiError(
              400,
              `Arquivo inválido: ${rejeitados.map((r) => `${r.arquivo.name} (${r.motivo})`).join(", ")}`
            );
          }
          const corpoVinheta = dadosFormVinhetaLote(validos, {
            nome: formInsercao.nome,
            categoria_id: formInsercao.categoria_id,
            cor: formInsercao.cor,
            uso: formInsercao.uso,
            papel: formInsercao.papel,
          });
          const criados = await apiFetchForm<BibliotecaAudioItem[]>("/biblioteca-audio", corpoVinheta, "POST");
          novosItens = criados.map((item) => ({
            bloco: `vinheta:${item.id}`,
            nome: item.nome,
            tipo: "biblioteca",
            papel: item.papel ?? formInsercao.papel,
          }));
        } else {
          const corpoVinheta = dadosFormVinheta(
            { ...formInsercao, arquivo: formInsercao.arquivos[0] ?? null },
            false
          );
          await apiFetchForm<BibliotecaAudioItem>(`/biblioteca-audio/${formInsercao.id}`, corpoVinheta, "PUT");
        }
      } else if (
        formInsercao.id === null &&
        formInsercao.tipo_conteudo === "audio" &&
        formInsercao.arquivos.length > 1
      ) {
        const { validos, rejeitados } = validarArquivosAudio(formInsercao.arquivos);
        if (rejeitados.length > 0) {
          throw new ApiError(
            400,
            `Arquivo inválido: ${rejeitados.map((r) => `${r.arquivo.name} (${r.motivo})`).join(", ")}`
          );
        }
        const dadosLote = dadosFormPatrocinadoresLote(validos, formInsercao.categoria_id);
        const criados = await apiFetchForm<Patrocinador[]>("/patrocinadores/lote", dadosLote, "POST");
        novosItens = criados.map((item) => ({
          bloco: `patrocinador:${item.id}`,
          nome: item.nome,
          tipo: "propaganda",
        }));
      } else {
        const dados = new FormData();
        dados.set("nome", formInsercao.nome);
        if (formInsercao.categoria_id !== null) dados.set("categoria_id", String(formInsercao.categoria_id));
        dados.set("tipo_conteudo", formInsercao.tipo_conteudo);
        if (formInsercao.tipo_conteudo === "texto") {
          dados.set("texto", formInsercao.texto);
          if (formInsercao.voz_id) dados.set("voz_id", formInsercao.voz_id);
        } else if (formInsercao.arquivos[0]) {
          dados.set("arquivo", formInsercao.arquivos[0]);
        }
        if (formInsercao.id !== null) dados.set("ativo", String(formInsercao.ativo));

        if (formInsercao.id === null) {
          const criado = await apiFetchForm<Patrocinador>("/patrocinadores", dados, "POST");
          novosItens = [{ bloco: `patrocinador:${criado.id}`, nome: criado.nome, tipo: "propaganda" }];
        } else {
          await apiFetchForm<Patrocinador>(`/patrocinadores/${formInsercao.id}`, dados, "PUT");
        }
      }

      if (novosItens.length > 0) {
        setBannerImportacao({
          mensagem: `${novosItens.length} item${novosItens.length === 1 ? "" : "s"} adicionado${
            novosItens.length === 1 ? "" : "s"
          } em "${nomeCategoria}".`,
          itens: novosItens,
        });
      }
      setFormInsercao(null);
      carregar();
    } catch (err) {
      setErro(err instanceof ApiError ? err.message : "Erro ao salvar inserção");
    } finally {
      setSalvando(false);
    }
  }

  async function excluirInsercao() {
    if (!paraExcluirInsercao) return;
    try {
      if (paraExcluirInsercao.tipo === "biblioteca") {
        await apiFetch(`/biblioteca-audio/${paraExcluirInsercao.item.id}`, { method: "DELETE" });
      } else {
        await apiFetch(`/patrocinadores/${paraExcluirInsercao.item.id}`, { method: "DELETE" });
      }
      carregar();
    } catch (err) {
      setErro(err instanceof ApiError ? err.message : "Erro ao excluir inserção");
    } finally {
      setParaExcluirInsercao(null);
    }
  }

  // Sempre mostra todas as categorias cadastradas (mesmo vazias) + "Sem categoria" se houver algo lá.
  const semCategoriaTemItens =
    vinhetas.some((v) => v.categoria_id === null) || propagandas.some((p) => p.categoria_id === null);
  const gruposExibidos: { id: number | null; nome: string; tipo: "biblioteca" | "propaganda" | null }[] = [
    ...categorias.map((c) => ({ id: c.id as number | null, nome: c.nome, tipo: c.tipo })),
    ...(semCategoriaTemItens ? [{ id: null, nome: "Sem categoria", tipo: null }] : []),
  ];

  return (
    <AppShell title="Vinhetagem" maxWidthClassName="max-w-6xl">
      <div className="flex flex-wrap items-start justify-between gap-3 mb-5">
        <p className="text-sm text-fg/65 max-w-2xl">
          Arraste vários áudios direto sobre qualquer categoria (Vinhetas, Efeitos Sonoros, Comerciais…) para importar
          em lote. Vinhetas de biblioteca aparecem no cartwall do{" "}
          <Link href="/live" className="text-acento-claro underline hover:text-acento-dim">
            Ao Vivo
          </Link>
          ; use &quot;Na programação&quot; para inserir áudios em programas existentes sem editar um por um.
        </p>
        <div className="flex flex-wrap gap-2 shrink-0">
          <button
            type="button"
            onClick={() => setFormCategoria({ id: null, nome: "", tipo: "biblioteca" })}
            className="rounded-xl bg-brand-500 px-4 py-2 text-sm font-medium text-on-brand hover:bg-brand-600"
          >
            + Categoria
          </button>
        </div>
      </div>

      {erro && <p role="alert" className="text-sm text-laranja mb-4">{erro}</p>}
      {avisoSucesso && (
        <div className="flex items-center justify-between gap-3 rounded-2xl border border-ciano/40 bg-ciano/10 px-4 py-3 mb-4 text-sm text-fg">
          <span>{avisoSucesso}</span>
          <button
            type="button"
            onClick={() => setAvisoSucesso("")}
            aria-label="Fechar aviso"
            className="shrink-0 text-xs font-medium text-fg/65 hover:text-fg"
          >
            ×
          </button>
        </div>
      )}
      {bannerImportacao && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-acento-claro/40 bg-acento/10 px-4 py-3 mb-5 text-sm">
          <div className="min-w-0 flex-1">
            <p className="font-medium text-fg">{bannerImportacao.mensagem}</p>
            {bannerImportacao.aviso && (
              <p className="text-xs text-laranja mt-0.5">{bannerImportacao.aviso}</p>
            )}
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => setItensParaProgramacao(bannerImportacao.itens)}
              className="rounded-xl bg-brand-500 px-3.5 py-1.5 text-xs font-medium text-on-brand hover:bg-brand-600 transition-transform duration-100 active:scale-[0.98]"
            >
              Inserir na programação…
            </button>
            <button
              type="button"
              onClick={() => setBannerImportacao(null)}
              aria-label="Fechar resumo da importação"
              className="rounded-lg px-2 py-1 text-xs text-fg/65 hover:text-fg"
            >
              ×
            </button>
          </div>
        </div>
      )}

      {carregando ? (
        <p className="flex items-center gap-2 text-sm text-fg/65">
          <LocufySpin size={16} /> Carregando…
        </p>
      ) : categorias.length === 0 && vinhetas.length === 0 && propagandas.length === 0 ? (
        <div className="bg-surface rounded-3xl border border-border-strong shadow-theme-xs p-6">
          <p className="text-sm text-fg/65">
            Nada cadastrado ainda. Comece criando uma categoria (ex.: &quot;Vinhetas&quot;, &quot;Comerciais&quot;) e
            depois adicione inserções dentro dela.
          </p>
        </div>
      ) : (
        <div className="space-y-5">
          {gruposExibidos.map((categoria) => {
            const categoriaId = categoria.id;
            const chave = chaveCategoria(categoriaId);
            const itensDaCategoria: (
              | { tipo: "biblioteca"; item: BibliotecaAudioItem }
              | { tipo: "propaganda"; item: Patrocinador }
            )[] = [
              ...vinhetas.filter((v) => v.categoria_id === categoriaId).map((item) => ({ tipo: "biblioteca" as const, item })),
              ...propagandas
                .filter((p) => p.categoria_id === categoriaId)
                .map((item) => ({ tipo: "propaganda" as const, item })),
            ].sort((a, b) => a.item.nome.localeCompare(b.item.nome));

            const filtro = filtros[chave] ?? "";
            const itensFiltrados = filtro.trim()
              ? itensDaCategoria.filter((entrada) =>
                  entrada.item.nome.toLowerCase().includes(filtro.trim().toLowerCase())
                )
              : itensDaCategoria;

            const totalPaginas = Math.max(1, Math.ceil(itensFiltrados.length / ITENS_POR_PAGINA));
            const paginaAtual = Math.min(paginas[chave] ?? 1, totalPaginas);
            const itensPaginados = itensFiltrados.slice(
              (paginaAtual - 1) * ITENS_POR_PAGINA,
              paginaAtual * ITENS_POR_PAGINA
            );

            function mudarPagina(pagina: number) {
              setPaginas((atual) => ({ ...atual, [chave]: pagina }));
            }

            const itensProgramaveis: ItemInsercaoProgramacao[] = itensDaCategoria
              .filter((entrada) => {
                if (entrada.tipo === "propaganda") return entrada.item.ativo;
                const papel = entrada.item.papel ?? inferirPapelPorCategoria(categoria.nome);
                return entrada.item.ativo && temAudio(entrada.item) && papel !== "efeito";
              })
              .map((entrada) => ({
                bloco:
                  entrada.tipo === "biblioteca"
                    ? `vinheta:${entrada.item.id}`
                    : `patrocinador:${entrada.item.id}`,
                nome: entrada.item.nome,
                tipo: entrada.tipo,
                papel:
                  entrada.tipo === "biblioteca"
                    ? (entrada.item.papel ?? inferirPapelPorCategoria(categoria.nome))
                    : undefined,
              }));
            const categoriaSoEfeitos =
              categoria.tipo === "biblioteca" && inferirPapelPorCategoria(categoria.nome) === "efeito";

            const aceitaArraste = categoria.tipo !== null;
            const arrastandoAqui = aceitaArraste && categoriaArrastando === chave;
            const enviandoAqui = enviandoCategoria?.chave === chave;

            return (
              <section
                key={categoriaId ?? "sem-categoria"}
                data-testid={`categoria-card-${chave}`}
                onDragOver={
                  aceitaArraste
                    ? (e) => {
                        if (e.dataTransfer.types.includes("Files")) {
                          e.preventDefault();
                          setCategoriaArrastando(chave);
                        }
                      }
                    : undefined
                }
                onDragLeave={
                  aceitaArraste
                    ? (e) => {
                        if (!e.currentTarget.contains(e.relatedTarget as Node)) {
                          setCategoriaArrastando((atual) => (atual === chave ? null : atual));
                        }
                      }
                    : undefined
                }
                onDrop={
                  aceitaArraste
                    ? (e) => {
                        if (!e.dataTransfer.files || e.dataTransfer.files.length === 0) return;
                        e.preventDefault();
                        setCategoriaArrastando(null);
                        void importarEmLoteNaCategoria(
                          { id: categoriaId, nome: categoria.nome, tipo: categoria.tipo! },
                          e.dataTransfer.files
                        );
                      }
                    : undefined
                }
                className={`bg-surface rounded-3xl border shadow-theme-xs p-5 transition-all duration-150 ease-out ${
                  arrastandoAqui
                    ? "border-acento-claro bg-acento/10 ring-2 ring-acento-claro/25"
                    : "border-border-strong"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-y-2 mb-4">
                  <div className="flex items-center gap-2">
                    <h2 className="font-display text-base font-bold text-fg">{categoria.nome}</h2>
                    {categoria.tipo && (
                      <span className="rounded-full bg-fg/5 px-2 py-0.5 text-[10px] font-mono uppercase tracking-wide text-fg/65">
                        {categoria.tipo === "biblioteca" ? "Biblioteca" : "Propaganda"}
                      </span>
                    )}
                    {itensDaCategoria.length > 0 && (
                      <span className="font-mono text-xs text-fg/55">{itensDaCategoria.length}</span>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-3">
                    {itensProgramaveis.length > 0 ? (
                      <button
                        type="button"
                        onClick={() => setItensParaProgramacao(itensProgramaveis)}
                        className="text-xs font-medium text-ciano hover:text-ciano/80"
                      >
                        Na programação ({itensProgramaveis.length})
                      </button>
                    ) : categoriaSoEfeitos && itensDaCategoria.length > 0 ? (
                      <span className="text-[11px] font-mono text-fg/55">Cartwall ao vivo</span>
                    ) : null}
                    {categoriaId !== null && categoria.tipo && (
                      <>
                        <button
                          type="button"
                          onClick={() => setFormCategoria({ id: categoriaId, nome: categoria.nome, tipo: categoria.tipo! })}
                          className="text-xs font-medium text-acento-claro hover:text-acento-dim"
                        >
                          Renomear
                        </button>
                        <button
                          type="button"
                          onClick={() => setParaExcluirCategoria({ id: categoriaId, nome: categoria.nome, tipo: categoria.tipo! })}
                          className="text-xs font-medium text-laranja hover:text-laranja/80"
                        >
                          Excluir categoria
                        </button>
                        <button
                          type="button"
                          onClick={() => setFormInsercao(novaInsercaoVazia(categoria.tipo!, categoriaId, categoria.nome))}
                          className="text-xs font-medium text-acento-claro hover:text-acento-dim"
                        >
                          + Inserção
                        </button>
                      </>
                    )}
                  </div>
                </div>

                {aceitaArraste && (
                  <div className="mb-3">
                    <input
                      ref={(el) => {
                        inputsLoteRef.current[chave] = el;
                      }}
                      type="file"
                      multiple
                      accept={ACCEPT_AUDIO}
                      aria-label={`Importar vários áudios em ${categoria.nome}`}
                      onChange={(e) => {
                        if (e.target.files && e.target.files.length > 0) {
                          void importarEmLoteNaCategoria(
                            { id: categoriaId, nome: categoria.nome, tipo: categoria.tipo! },
                            e.target.files
                          );
                          e.target.value = "";
                        }
                      }}
                      className="sr-only"
                    />
                    <button
                      type="button"
                      disabled={enviandoAqui}
                      onClick={() => inputsLoteRef.current[chave]?.click()}
                      className={`w-full rounded-2xl border border-dashed px-4 py-2.5 text-center text-xs transition-all duration-150 ease-out ${
                        arrastandoAqui
                          ? "border-acento-claro bg-acento/15 font-medium text-fg"
                          : "border-border-strong/80 bg-bg/40 text-fg/65 hover:border-acento-claro/50 hover:bg-fg/5 hover:text-fg"
                      }`}
                    >
                      {enviandoAqui ? (
                        <span className="inline-flex items-center gap-2 text-fg">
                          <LocufySpin size={14} /> Enviando {enviandoCategoria.quantidade} áudio
                          {enviandoCategoria.quantidade === 1 ? "" : "s"}…
                        </span>
                      ) : arrastandoAqui ? (
                        `Solte os áudios para adicionar em "${categoria.nome}"`
                      ) : (
                        `Arraste vários áudios aqui ou clique para importar em "${categoria.nome}" (mp3, m4a, wav, ogg)`
                      )}
                    </button>
                  </div>
                )}

                {itensDaCategoria.length === 0 ? (
                  <p className="text-sm text-fg/65">Nada cadastrado nessa categoria.</p>
                ) : (
                  <>
                    {itensDaCategoria.length > ITENS_POR_PAGINA && (
                      <input
                        type="text"
                        value={filtro}
                        onChange={(e) => {
                          setFiltros((atual) => ({ ...atual, [chave]: e.target.value }));
                          mudarPagina(1);
                        }}
                        placeholder="Filtrar por nome…"
                        className={`${inputClass} mb-3`}
                      />
                    )}
                    {itensFiltrados.length === 0 ? (
                      <p className="text-sm text-fg/65">Nenhum item encontrado pro filtro.</p>
                    ) : (
                      <div className="space-y-1.5">
                        {itensPaginados.map((entrada) =>
                          entrada.tipo === "biblioteca" ? (
                        <div
                          key={`vinheta-${entrada.item.id}`}
                          className="flex items-center gap-2 rounded-xl border border-border px-2.5 py-1.5 text-sm"
                        >
                          <button
                            type="button"
                            onClick={() => tocarVinheta(entrada.item)}
                            disabled={!temAudio(entrada.item)}
                            className="shrink-0 text-acento-claro hover:text-acento-dim disabled:opacity-40"
                            title={temAudio(entrada.item) ? "Tocar" : "Áudio ainda não gerado"}
                          >
                            {tocandoId === entrada.item.id ? <LocufySpin size={14} /> : "▶"}
                          </button>
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-1.5 min-w-0">
                              <p className={`truncate ${entrada.item.ativo ? "text-fg" : "text-fg/65"}`}>
                                {entrada.item.nome}
                              </p>
                              {entrada.item.papel && (
                                <span className="shrink-0 rounded-full bg-fg/5 px-2 py-0.5 font-mono text-[10px] text-fg/65">
                                  {ROTULO_PAPEL_VINHETA[entrada.item.papel] ?? entrada.item.papel}
                                </span>
                              )}
                            </div>
                            {entrada.item.origem === "auto" && (
                              <p className="text-xs text-fg/65">
                                {entrada.item.status === "pronta"
                                  ? "Gerada para o programa"
                                  : entrada.item.status === "erro"
                                    ? "Gerada para o programa · sem áudio mixado"
                                    : "Gerando trilha e mixando…"}
                              </p>
                            )}
                          </div>
                          <span className="shrink-0 font-mono text-xs text-fg/65">
                            {formatarDuracao(entrada.item.duracao_segundos)}
                          </span>
                          {temAudio(entrada.item) &&
                            entrada.item.ativo &&
                            (entrada.item.papel ?? inferirPapelPorCategoria(categoria.nome)) !== "efeito" && (
                            <button
                              type="button"
                              onClick={() =>
                                setItensParaProgramacao([
                                  {
                                    bloco: `vinheta:${entrada.item.id}`,
                                    nome: entrada.item.nome,
                                    tipo: "biblioteca",
                                    papel: entrada.item.papel ?? inferirPapelPorCategoria(categoria.nome),
                                  },
                                ])
                              }
                              className="shrink-0 text-xs font-medium text-ciano hover:text-ciano/80"
                            >
                              Programação
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => editarVinheta(entrada.item)}
                            className="shrink-0 text-xs font-medium text-acento-claro hover:text-acento-dim"
                          >
                            Editar
                          </button>
                          <button
                            type="button"
                            onClick={() => setParaExcluirInsercao({ tipo: "biblioteca", item: entrada.item })}
                            className="shrink-0 text-xs font-medium text-laranja hover:text-laranja/80"
                          >
                            Excluir
                          </button>
                        </div>
                      ) : (
                        <div
                          key={`propaganda-${entrada.item.id}`}
                          className="flex items-center gap-2 rounded-xl border border-border px-2.5 py-1.5 text-sm"
                        >
                          <div className="min-w-0 flex-1">
                            <p className={`truncate ${entrada.item.ativo ? "text-fg" : "text-fg/65"}`}>
                              {entrada.item.nome}
                              {!entrada.item.ativo && (
                                <span className="ml-2 text-xs font-medium text-fg/65">(inativo)</span>
                              )}
                            </p>
                            <p className="text-xs text-fg/65 font-mono">
                              {entrada.item.tipo_conteudo === "texto"
                                ? "Texto lido pela voz do radialista"
                                : `Áudio${entrada.item.audio_nome_original ? ` · ${entrada.item.audio_nome_original}` : ""}`}
                            </p>
                          </div>
                          {entrada.item.ativo && (
                            <button
                              type="button"
                              onClick={() =>
                                setItensParaProgramacao([
                                  {
                                    bloco: `patrocinador:${entrada.item.id}`,
                                    nome: entrada.item.nome,
                                    tipo: "propaganda",
                                  },
                                ])
                              }
                              className="shrink-0 text-xs font-medium text-ciano hover:text-ciano/80"
                            >
                              Programação
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => editarPropaganda(entrada.item)}
                            className="shrink-0 text-xs font-medium text-acento-claro hover:text-acento-dim"
                          >
                            Editar
                          </button>
                          <button
                            type="button"
                            onClick={() => setParaExcluirInsercao({ tipo: "propaganda", item: entrada.item })}
                            className="shrink-0 text-xs font-medium text-laranja hover:text-laranja/80"
                          >
                            Excluir
                          </button>
                        </div>
                          )
                        )}
                      </div>
                    )}
                    {totalPaginas > 1 && (
                      <div className="flex items-center justify-end gap-3 mt-3">
                        <button
                          type="button"
                          disabled={paginaAtual <= 1}
                          onClick={() => mudarPagina(paginaAtual - 1)}
                          className="text-xs font-medium text-acento-claro hover:text-acento-dim disabled:opacity-40 disabled:hover:text-acento-claro"
                        >
                          ◀ Anterior
                        </button>
                        <span className="text-xs font-mono text-fg/65">
                          Página {paginaAtual} de {totalPaginas}
                        </span>
                        <button
                          type="button"
                          disabled={paginaAtual >= totalPaginas}
                          onClick={() => mudarPagina(paginaAtual + 1)}
                          className="text-xs font-medium text-acento-claro hover:text-acento-dim disabled:opacity-40 disabled:hover:text-acento-claro"
                        >
                          Próxima ▶
                        </button>
                      </div>
                    )}
                  </>
                )}
              </section>
            );
          })}
        </div>
      )}

      <Modal
        open={formCategoria !== null}
        onClose={() => setFormCategoria(null)}
        title={formCategoria?.id === null ? "Nova categoria" : "Renomear categoria"}
      >
        {formCategoria && (
          <form onSubmit={salvarCategoria} className="space-y-4">
            <div>
              <label htmlFor="vinhetagem-nome-da-categoria" className={labelClass}>Nome da categoria</label>
              <input
                id="vinhetagem-nome-da-categoria"
                type="text"
                required
                value={formCategoria.nome}
                onChange={(e) => setFormCategoria({ ...formCategoria, nome: e.target.value })}
                className={inputClass}
                placeholder="Ex.: Vinhetas, Comerciais, Efeitos"
              />
            </div>
            <div>
              <label className={labelClass}>Tipo</label>
              <div className="flex gap-4 text-sm text-fg/80">
                <label className="flex items-center gap-1.5">
                  <input
                    type="radio"
                    checked={formCategoria.tipo === "biblioteca"}
                    onChange={() => setFormCategoria({ ...formCategoria, tipo: "biblioteca" })}
                  />
                  Biblioteca (áudio pro cartwall)
                </label>
                <label className="flex items-center gap-1.5">
                  <input
                    type="radio"
                    checked={formCategoria.tipo === "propaganda"}
                    onChange={() => setFormCategoria({ ...formCategoria, tipo: "propaganda" })}
                  />
                  Propaganda (patrocinador)
                </label>
              </div>
              <p className="text-xs text-fg/65 mt-1.5">
                Define o que pode ser adicionado dentro dessa categoria.
              </p>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setFormCategoria(null)}
                className="rounded-xl px-4 py-2.5 text-sm font-medium text-fg/65 hover:text-fg"
              >
                Cancelar
              </button>
              <button
                type="submit"
                disabled={salvando}
                className="rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-medium text-on-brand hover:bg-brand-600 disabled:opacity-60"
              >
                {salvando ? "Salvando…" : "Salvar"}
              </button>
            </div>
          </form>
        )}
      </Modal>

      <Modal
        open={formInsercao !== null}
        onClose={() => setFormInsercao(null)}
        title={formInsercao?.id === null ? "Nova inserção" : "Editar inserção"}
      >
        {formInsercao && (
          <form onSubmit={salvarInsercao} className="space-y-4">
            <div>
              <label htmlFor="vinhetagem-nome" className={labelClass}>Nome</label>
              <input
                id="vinhetagem-nome"
                type="text"
                required={
                  formInsercao.id !== null ||
                  (formInsercao.tipo === "propaganda" && formInsercao.tipo_conteudo === "texto") ||
                  formInsercao.arquivos.length <= 1
                }
                value={formInsercao.nome}
                onChange={(e) => setFormInsercao({ ...formInsercao, nome: e.target.value })}
                className={inputClass}
                placeholder={formInsercao.tipo === "biblioteca" ? "Ex.: Vinheta de abertura" : "Ex.: Mercado Bom Preço"}
              />
              {formInsercao.id === null &&
                (formInsercao.tipo === "biblioteca" || formInsercao.tipo_conteudo === "audio") &&
                formInsercao.arquivos.length > 1 && (
                  <p className="text-xs text-fg/65 mt-1.5">
                    Vários arquivos selecionados: cada item usa o nome do próprio arquivo.
                  </p>
                )}
            </div>

            <div>
              <label className={labelClass}>Categoria</label>
              <SeletorCategoria
                categorias={categorias}
                tipo={formInsercao.tipo}
                value={formInsercao.categoria_id}
                onChange={(categoria_id) => {
                  const nomeCat = categorias.find((c) => c.id === categoria_id)?.nome;
                  setFormInsercao({
                    ...formInsercao,
                    categoria_id,
                    ...(formInsercao.id === null && formInsercao.tipo === "biblioteca"
                      ? { papel: inferirPapelPorCategoria(nomeCat) }
                      : {}),
                  });
                }}
              />
              <p className="text-xs text-fg/65 mt-1.5">
                {formInsercao.tipo === "biblioteca" ? "Categorias de biblioteca" : "Categorias de propaganda"} apenas.
              </p>
            </div>

            {formInsercao.tipo === "biblioteca" ? (
              <>
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label htmlFor="vinhetagem-cor-do-card-opcional" className={labelClass}>Cor do card (opcional)</label>
                    <input
                      id="vinhetagem-cor-do-card-opcional"
                      type="color"
                      value={formInsercao.cor || "#e8a33d"}
                      onChange={(e) => setFormInsercao({ ...formInsercao, cor: e.target.value })}
                      className="h-10 w-full rounded-xl border border-border-strong bg-bg"
                    />
                  </div>
                  <div>
                    <label htmlFor="vinhetagem-ordem-no-cartwall" className={labelClass}>Ordem no cartwall</label>
                    <input
                      id="vinhetagem-ordem-no-cartwall"
                      type="number"
                      value={formInsercao.ordem}
                      onChange={(e) => setFormInsercao({ ...formInsercao, ordem: Number(e.target.value) })}
                      className={inputClass}
                    />
                  </div>
                </div>
                <div>
                  <label htmlFor="vinhetagem-arquivo-de-audio-mp3" className={labelClass}>
                    {formInsercao.id === null ? "Arquivos de áudio" : "Arquivo de áudio"} (mp3, m4a, wav ou ogg, até 15MB cada)
                  </label>
                  <AudioDropzone
                    id="vinhetagem-arquivo-de-audio-mp3"
                    arquivos={formInsercao.arquivos}
                    onChange={(arquivos) => setFormInsercao({ ...formInsercao, arquivos })}
                    multiple={formInsercao.id === null}
                    hint={
                      formInsercao.id !== null
                        ? "Deixe em branco pra manter o áudio atual."
                        : "Arraste vários arquivos ou clique para criar uma inserção para cada áudio."
                    }
                  />
                </div>
                <div>
                  <label htmlFor="vinhetagem-papel-na-programacao" className={labelClass}>Função na programação</label>
                  <select
                    id="vinhetagem-papel-na-programacao"
                    value={formInsercao.papel}
                    onChange={(e) => setFormInsercao({ ...formInsercao, papel: e.target.value as PapelVinheta })}
                    className={inputClass}
                  >
                    {PAPEIS_VINHETA_OPCOES.map((opcao) => (
                      <option key={opcao.value} value={opcao.value}>
                        {opcao.label} — {opcao.descricao}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="vinhetagem-uso-no-ao-vivo" className={labelClass}>Uso no ao vivo</label>
                  <select
                    id="vinhetagem-uso-no-ao-vivo"
                    value={formInsercao.uso}
                    onChange={(e) => setFormInsercao({ ...formInsercao, uso: e.target.value as UsoVinheta })}
                    className={inputClass}
                  >
                    <option value="generica">Genérica (toca em qualquer ponto)</option>
                    <option value="promocao">Promoção (não toca logo depois de notícia)</option>
                  </select>
                </div>
                {formInsercao.id !== null && (
                  <label className="flex items-center gap-1.5 text-sm text-fg/80">
                    <input
                      type="checkbox"
                      checked={formInsercao.ativo}
                      onChange={(e) => setFormInsercao({ ...formInsercao, ativo: e.target.checked })}
                    />
                    Ativo (aparece no cartwall do Ao Vivo)
                  </label>
                )}
              </>
            ) : (
              <>
                <div>
                  <label className={labelClass}>Tipo de conteúdo</label>
                  <div className="flex gap-4 text-sm text-fg/80">
                    <label className="flex items-center gap-1.5">
                      <input
                        type="radio"
                        checked={formInsercao.tipo_conteudo === "texto"}
                        onChange={() => setFormInsercao({ ...formInsercao, tipo_conteudo: "texto" })}
                      />
                      Texto (o radialista lê ao vivo)
                    </label>
                    <label className="flex items-center gap-1.5">
                      <input
                        type="radio"
                        checked={formInsercao.tipo_conteudo === "audio"}
                        onChange={() => setFormInsercao({ ...formInsercao, tipo_conteudo: "audio" })}
                      />
                      Áudio pronto (upload)
                    </label>
                  </div>
                </div>

                {formInsercao.tipo_conteudo === "texto" ? (
                  <div className="space-y-4">
                    <div>
                      <label htmlFor="vinhetagem-texto-do-anuncio" className={labelClass}>Texto do anúncio</label>
                      <textarea
                        id="vinhetagem-texto-do-anuncio"
                        required
                        rows={4}
                        value={formInsercao.texto}
                        onChange={(e) => setFormInsercao({ ...formInsercao, texto: e.target.value })}
                        className={inputClass}
                        placeholder="Texto exato que o radialista vai ler, sem parafrasear…"
                      />
                    </div>
                    {radialistas.length > 1 && (
                      <div>
                        <label className={labelClass}>Voz que lê este patrocinador</label>
                        <VoiceSelect
                          value={formInsercao.voz_id}
                          onChange={(vozId) => setFormInsercao({ ...formInsercao, voz_id: vozId })}
                        />
                        <p className="text-xs text-fg/65 mt-1.5">
                          Sem escolha aqui, o patrocinador é lido com a voz do radialista que estiver no ar.
                        </p>
                      </div>
                    )}
                  </div>
                ) : (
                  <div>
                    <label htmlFor="vinhetagem-arquivo-de-audio-mp3-2" className={labelClass}>
                      {formInsercao.id === null ? "Arquivos de áudio" : "Arquivo de áudio"} (mp3, m4a, wav ou ogg, até 15MB cada)
                    </label>
                    <AudioDropzone
                      id="vinhetagem-arquivo-de-audio-mp3-2"
                      arquivos={formInsercao.arquivos}
                      onChange={(arquivos) => setFormInsercao({ ...formInsercao, arquivos })}
                      multiple={formInsercao.id === null}
                      hint={
                        formInsercao.id !== null
                          ? "Deixe em branco pra manter o áudio atual."
                          : "Arraste vários comerciais ou clique para importar todos de uma vez."
                      }
                    />
                  </div>
                )}

                {formInsercao.id !== null && (
                  <label className="flex items-center gap-1.5 text-sm text-fg/80">
                    <input
                      type="checkbox"
                      checked={formInsercao.ativo}
                      onChange={(e) => setFormInsercao({ ...formInsercao, ativo: e.target.checked })}
                    />
                    Ativo (aparece pra ser inserido nos blocos do programa)
                  </label>
                )}
              </>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setFormInsercao(null)}
                className="rounded-xl px-4 py-2.5 text-sm font-medium text-fg/65 hover:text-fg"
              >
                Cancelar
              </button>
              <button
                type="submit"
                disabled={salvando}
                className="rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-medium text-on-brand hover:bg-brand-600 disabled:opacity-60"
              >
                {salvando ? "Salvando…" : "Salvar"}
              </button>
            </div>
          </form>
        )}
      </Modal>

      <ConfirmDialog
        open={paraExcluirCategoria !== null}
        title="Excluir categoria"
        mensagem={`Excluir "${paraExcluirCategoria?.nome}"? As inserções dessa categoria passam pra "Sem categoria". Essa ação não pode ser desfeita.`}
        onConfirmar={() => paraExcluirCategoria && excluirCategoria(paraExcluirCategoria)}
        onCancelar={() => setParaExcluirCategoria(null)}
      />

      <InserirNaProgramacaoModal
        open={itensParaProgramacao !== null}
        onClose={() => setItensParaProgramacao(null)}
        itens={itensParaProgramacao ?? []}
        onConcluido={(msg) => setAvisoSucesso(msg)}
      />

      <ConfirmDialog
        open={paraExcluirInsercao !== null}
        title="Excluir inserção"
        mensagem={`Excluir "${paraExcluirInsercao?.item.nome}"? Essa ação não pode ser desfeita.`}
        onConfirmar={excluirInsercao}
        onCancelar={() => setParaExcluirInsercao(null)}
      />
    </AppShell>
  );
}
