import { apiFetch } from "./api";
import type { MusicaBloco, Silencio, TentativaFaixa } from "./liveTypes";

export type ConfirmacaoBloco = { bloco_id?: number | null; bloco_token?: string | null; bloco_programa_id?: number | null };
let player: string | null = null;
function identidade() {
  // Cada aba é um player distinto; sessionStorage é copiado ao duplicar uma aba.
  if (!player) player = crypto.randomUUID();
  return player;
}

export async function informarBloco(bloco: ConfirmacaoBloco, estado: "reproduzindo" | "concluido" | "falhou" | "interrompido" | "heartbeat",
  detalhes?: { duracao_s?: number; motivo?: string; faixas_executadas?: MusicaBloco[]; falhas?: string[];
    tentativas?: TentativaFaixa[]; silencios?: Silencio[]; cama?: string }) {
  if (!bloco.bloco_id || !bloco.bloco_token) return;
  return apiFetch(`/ouvintes/transmissao/blocos/${bloco.bloco_id}/eventos`, {
    method: "POST", body: JSON.stringify({ token: bloco.bloco_token, player_id: identidade(), estado, ...detalhes }),
  });
}

// Bloco preparado que não vai ao ar: o servidor devolve as faixas reservadas ao repertório.
export async function cancelarBloco(bloco: ConfirmacaoBloco) {
  if (!bloco.bloco_id || !bloco.bloco_token) return;
  try {
    await apiFetch(`/ouvintes/transmissao/blocos/${bloco.bloco_id}/cancelar`, {
      method: "POST", body: JSON.stringify({ token: bloco.bloco_token }),
    });
  } catch {
    // O servidor também descarta o que ficou para trás quando o bloco seguinte começa a tocar.
  }
}
