// O estado fica em memória: nenhuma credencial é guardada pelo JavaScript.
export const EVENTO_SESSAO_AO_VIVO = "locufy:sessao-ao-vivo";
let transmissoes = 0;
let pendente = false;

export function protegerSessaoAoVivo(): () => void {
  transmissoes += 1;
  let liberada = false;
  return () => {
    if (liberada) return;
    liberada = true;
    transmissoes -= 1;
    if (!transmissoes) restaurarSessaoAoVivo();
  };
}

export function sessaoAoVivoPendente(): boolean {
  return pendente;
}

export function restaurarSessaoAoVivo(): void {
  pendente = false;
  if (typeof window !== "undefined") window.dispatchEvent(new Event(EVENTO_SESSAO_AO_VIVO));
}

export function tratarSessaoRecusada(): void {
  if (typeof window === "undefined") return;
  if (!transmissoes) {
    window.location.href = "/login";
    return;
  }
  if (pendente) return;
  pendente = true;
  window.dispatchEvent(new Event(EVENTO_SESSAO_AO_VIVO));
}
