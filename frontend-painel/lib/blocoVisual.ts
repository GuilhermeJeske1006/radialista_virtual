// Categorizacao visual dos blocos da estrutura de um programa, pro roteiro (ver
// RoteiroBlocosEditor.tsx) se ler como uma "roda de programacao" -- musica vs. insercao
// produzida (vinheta/propaganda) vs. fala. So 3 grupos porque o app so tem 3 acentos de
// tema (acento/ciano/laranja, ver app/globals.css); laranja fica reservado pra acoes destrutivas.
export type BlocoKind = "musica" | "insercao" | "fala" | "custom";

const FALA_PRESETS = new Set([
  "abertura", "retomada", "identificacao", "comentario", "noticia", "chamada_ouvinte",
  "escalada", "giro", "servico", "plantao", "reporter",
]);
const VINHETA_RE = /^vinheta:(\d+|abertura|passagem|ida_intervalo|volta_intervalo)$/;
const PATROCINADOR_RE = /^patrocinador:\d+$/;

export function kindDoBloco(tipo: string): BlocoKind {
  if (tipo === "musica") return "musica";
  if (VINHETA_RE.test(tipo) || PATROCINADOR_RE.test(tipo)) return "insercao";
  if (FALA_PRESETS.has(tipo)) return "fala";
  return "custom";
}

export const CORES_BLOCO: Record<BlocoKind, { dot: string; borda: string; fundo: string }> = {
  musica: { dot: "bg-ciano", borda: "border-ciano/40", fundo: "bg-ciano/10" },
  insercao: { dot: "bg-acento", borda: "border-acento-claro/40", fundo: "bg-acento/10" },
  fala: { dot: "bg-fg/40", borda: "border-border-strong", fundo: "bg-bg" },
  custom: { dot: "bg-fg/20", borda: "border-border-strong border-dashed", fundo: "bg-bg" },
};

export const LEGENDA_BLOCO_KIND: Record<BlocoKind, string> = {
  musica: "Música",
  insercao: "Inserção",
  fala: "Fala",
  custom: "Personalizado",
};
