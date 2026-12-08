import { CategoriaVinheta } from "./types";

export type BibliotecaAudioItem = {
  id: number;
  nome: string;
  categoria_id: number | null;
  audio_nome_original: string | null;
  duracao_segundos: number | null;
  cor: string | null;
  ordem: number;
  ativo: boolean;
  // Vinheta gerada por programa (ver backend app/vinhetas/) -- upload manual vem
  // origem "manual", status "pronta" e o resto nulo.
  programa_id?: number | null;
  papel?: PapelVinheta | null;
  texto?: string | null;
  status?: StatusVinheta;
  origem?: "auto" | "manual";
  // F10: "promocao" não toca logo depois de bloco de notícia; "generica" toca em qualquer ponto.
  uso?: UsoVinheta;
};

export type UsoVinheta = "generica" | "promocao";

export const EXTENSOES_AUDIO_PERMITIDAS = [".mp3", ".m4a", ".wav", ".ogg"] as const;
export const TAMANHO_MAXIMO_AUDIO_BYTES = 15 * 1024 * 1024;
export const ACCEPT_AUDIO = "audio/*,.mp3,.m4a,.wav,.ogg";

export type ArquivoRejeitado = { arquivo: File; motivo: string };

export function validarArquivosAudio(arquivos: File[]): {
  validos: File[];
  rejeitados: ArquivoRejeitado[];
} {
  const validos: File[] = [];
  const rejeitados: ArquivoRejeitado[] = [];

  for (const arquivo of arquivos) {
    const nome = arquivo.name || "";
    const ponto = nome.lastIndexOf(".");
    const extensao = ponto >= 0 ? nome.slice(ponto).toLowerCase() : "";
    if (!EXTENSOES_AUDIO_PERMITIDAS.includes(extensao as (typeof EXTENSOES_AUDIO_PERMITIDAS)[number])) {
      rejeitados.push({ arquivo, motivo: "formato não suportado (use mp3, m4a, wav ou ogg)" });
      continue;
    }
    if (arquivo.size <= 0) {
      rejeitados.push({ arquivo, motivo: "arquivo vazio" });
      continue;
    }
    if (arquivo.size > TAMANHO_MAXIMO_AUDIO_BYTES) {
      rejeitados.push({ arquivo, motivo: "maior que 15MB" });
      continue;
    }
    validos.push(arquivo);
  }

  return { validos, rejeitados };
}

export function formatarTamanhoArquivo(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1).replace(".", ",")} MB`;
}

export type CamposFormVinheta = {
  nome: string;
  categoria_id: number | null;
  cor: string;
  ordem: number;
  ativo: boolean;
  uso: UsoVinheta;
  arquivo: File | null;
};

// Corpo do POST (criação) e do PUT (edição) de /biblioteca-audio. O POST aceita vários áudios e lê o campo
// `arquivos`; o PUT troca um só e lê `arquivo`.
export function dadosFormVinheta(campos: CamposFormVinheta, criando: boolean): FormData {
  const dados = new FormData();
  dados.set("nome", campos.nome);
  if (campos.categoria_id !== null) dados.set("categoria_id", String(campos.categoria_id));
  if (campos.cor) dados.set("cor", campos.cor);
  dados.set("ordem", String(campos.ordem));
  dados.set("ativo", String(campos.ativo));
  dados.set("uso", campos.uso);
  if (campos.arquivo) dados.set(criando ? "arquivos" : "arquivo", campos.arquivo);
  return dados;
}

export function dadosFormVinhetaLote(
  arquivos: File[],
  opcoes: { categoria_id: number | null; cor?: string; uso?: UsoVinheta; nome?: string }
): FormData {
  const dados = new FormData();
  if (opcoes.nome && arquivos.length === 1) dados.set("nome", opcoes.nome);
  if (opcoes.categoria_id !== null) dados.set("categoria_id", String(opcoes.categoria_id));
  if (opcoes.cor) dados.set("cor", opcoes.cor);
  dados.set("uso", opcoes.uso ?? "generica");
  for (const arquivo of arquivos) {
    dados.append("arquivos", arquivo);
  }
  return dados;
}

export function dadosFormPatrocinadoresLote(arquivos: File[], categoria_id: number | null): FormData {
  const dados = new FormData();
  if (categoria_id !== null) dados.set("categoria_id", String(categoria_id));
  for (const arquivo of arquivos) {
    dados.append("arquivos", arquivo);
  }
  return dados;
}

export type ModoInsercaoProgramacao = "intercalar" | "fim" | "inicio";

export type ItemInsercaoProgramacao = {
  bloco: string;
  nome: string;
  tipo: "biblioteca" | "propaganda";
};

export type ResultadoInsercaoPrograma = {
  programa_id: number;
  nome: string;
  adicionados: string[];
  ignorados: string[];
  estrutura_blocos: string[];
};

export type PapelVinheta = "abertura" | "passagem" | "encerramento";
export type StatusVinheta = "pendente" | "gerando" | "pronta" | "erro";

// Vinheta de programa como sai de GET /vinhetas (backend app/vinhetas/router.py).
export type Vinheta = {
  id: number;
  nome: string;
  programa_id: number | null;
  categoria_id: number | null;
  papel: PapelVinheta | null;
  texto: string | null;
  voz_id: string | null;
  trilha_id: number | null;
  trilha_origem: OrigemTrilha | null;
  volume_trilha_db: number;
  usar_trilha: boolean;
  status: StatusVinheta;
  erro_msg: string | null;
  origem: "auto" | "manual";
  ativo: boolean;
  tem_audio: boolean;
  duracao_segundos: number | null;
};

export type OrigemTrilha = "ia" | "banco" | "upload";

export type TrilhaVinheta = {
  id: number;
  programa_id: number | null;
  origem: OrigemTrilha;
  estilo: string | null;
  duracao_ms: number | null;
};

// Item da biblioteca que ainda nao tem arquivo (vinheta gerada pendente/sem TTS) nao pode ir pro
// cartwall -- nao ha o que tocar.
export function temAudio(item: BibliotecaAudioItem): boolean {
  return item.audio_nome_original != null;
}

export function formatarDuracao(segundos: number | null): string {
  if (segundos == null) return "--:--";
  const m = Math.floor(segundos / 60);
  const s = segundos % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

const SEM_CATEGORIA = "Sem categoria";

// Agrupa itens (vinhetas ou propagandas) por categoria, na ordem em que as categorias
// aparecem em `categorias`, com o grupo "Sem categoria" sempre por último.
export function agruparPorCategoria<T extends { categoria_id: number | null }>(
  itens: T[],
  categorias: CategoriaVinheta[]
): [{ id: number | null; nome: string }, T[]][] {
  const grupos = new Map<number | null, T[]>();
  for (const item of itens) {
    if (!grupos.has(item.categoria_id)) grupos.set(item.categoria_id, []);
    grupos.get(item.categoria_id)!.push(item);
  }

  const resultado: [{ id: number | null; nome: string }, T[]][] = [];
  for (const categoria of categorias) {
    const itensDaCategoria = grupos.get(categoria.id);
    if (itensDaCategoria) resultado.push([{ id: categoria.id, nome: categoria.nome }, itensDaCategoria]);
  }
  const semCategoria = grupos.get(null);
  if (semCategoria) resultado.push([{ id: null, nome: SEM_CATEGORIA }, semCategoria]);
  return resultado;
}
