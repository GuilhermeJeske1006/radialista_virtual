import { apiFetch } from "./api";
import type { MusicaBloco, Silencio, TentativaFaixa } from "./liveTypes";

export type ConfirmacaoBloco = { bloco_id?: number | null; bloco_token?: string | null; bloco_programa_id?: number | null };
export type DiagnosticoPlayer = {
  evento: "heartbeat" | "visibilitychange" | "pagehide" | "online" | "offline";
  visibilidade: "visible" | "hidden";
  online: boolean;
  atraso_timer_ms: number;
  executor: boolean;
  voz_s?: number;
};
let sinal: { primeiroEnvio: number; confirmadoEm: number | null; erro: string | null } | null = null;
export function sinalDoPlayer() { return sinal; }
export function limparSinalDoPlayer() { sinal = null; }
let player: string | null = null;
export function identidadePlayer() {
  // Cada aba é um player distinto; sessionStorage é copiado ao duplicar uma aba.
  if (!player) player = window.locufyExecutor?.playerId || crypto.randomUUID();
  return player;
}

export async function informarBloco(bloco: ConfirmacaoBloco, estado: "reproduzindo" | "concluido" | "falhou" | "interrompido" | "heartbeat",
  detalhes?: { duracao_s?: number; motivo?: string; faixas_executadas?: MusicaBloco[]; falhas?: string[];
    tentativas?: TentativaFaixa[]; silencios?: Silencio[]; cama?: string; diagnostico?: DiagnosticoPlayer }) {
  if (!bloco.bloco_id || !bloco.bloco_token) return;
  sinal ??= { primeiroEnvio: Date.now(), confirmadoEm: null, erro: null };
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8000);
  try {
    const resposta = await apiFetch(`/ouvintes/transmissao/blocos/${bloco.bloco_id}/eventos`, {
      method: "POST", signal: controller.signal, keepalive: true,
      body: JSON.stringify({ token: bloco.bloco_token, player_id: identidadePlayer(), estado, ...detalhes }),
    });
    sinal = { primeiroEnvio: sinal?.primeiroEnvio ?? Date.now(), confirmadoEm: Date.now(), erro: null };
    return resposta;
  } catch (erro) {
    if (sinal) sinal = { ...sinal, erro: erro instanceof Error ? erro.message : "Sem confirmação do servidor" };
    throw erro;
  } finally { clearTimeout(timer); }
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
