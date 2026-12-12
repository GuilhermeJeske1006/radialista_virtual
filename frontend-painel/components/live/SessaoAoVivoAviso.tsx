"use client";

import { useEffect, useState } from "react";
import { apiFetch, apiFetchComTimeout, ApiError } from "../../lib/api";
import { EVENTO_SESSAO_AO_VIVO, restaurarSessaoAoVivo, sessaoAoVivoPendente } from "../../lib/sessaoAoVivo";
import { useConta } from "../../lib/useConta";
import type { Conta } from "../../lib/types";
import { sinalDoPlayer } from "../../lib/blocosReproduzidos";

export default function SessaoAoVivoAviso({ ativa }: { ativa: boolean }) {
  const conta = useConta();
  const [pendente, setPendente] = useState(sessaoAoVivoPendente);
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [erro, setErro] = useState("");
  const [entrando, setEntrando] = useState(false);
  const [semSinal, setSemSinal] = useState(false);
  useEffect(() => {
    if (!ativa) return;
    const verificar = () => {
      const sinal = sinalDoPlayer();
      setSemSinal(!!sinal && Date.now() - (sinal.confirmadoEm ?? sinal.primeiroEnvio) > 45_000);
    };
    const timer = setInterval(verificar, 5000);
    return () => { clearInterval(timer); setSemSinal(false); };
  }, [ativa]);
  useEffect(() => {
    if (!ativa) return;
    const renovar = () => {
      if (!sessaoAoVivoPendente()) void apiFetchComTimeout("/auth/renovar", { method: "POST" }, 10_000).catch(() => {});
    };
    renovar();
    const timer = setInterval(renovar, 5 * 60_000);
    return () => clearInterval(timer);
  }, [ativa]);
  useEffect(() => {
    const atualizar = () => setPendente(sessaoAoVivoPendente());
    atualizar();
    window.addEventListener(EVENTO_SESSAO_AO_VIVO, atualizar);
    return () => window.removeEventListener(EVENTO_SESSAO_AO_VIVO, atualizar);
  }, []);

  async function entrar(evento: React.FormEvent) {
    evento.preventDefault();
    setEntrando(true);
    setErro("");
    try {
      const login = await apiFetchComTimeout<{ papel: string }>("/auth/login", {
        method: "POST", body: JSON.stringify({ email: conta?.email || email, senha }),
      }, 15_000);
      if (login.papel !== "usuario") throw new Error("Entre com a conta da rádio que iniciou esta transmissão.");
      const atual = await apiFetch<Conta>("/auth/me");
      if (conta && atual.id !== conta.id) {
        await apiFetch("/auth/logout", { method: "POST" }).catch(() => {});
        throw new Error("Use a mesma conta que iniciou esta transmissão.");
      }
      await apiFetchComTimeout("/auth/renovar", { method: "POST" }, 10_000);
      restaurarSessaoAoVivo();
    } catch (falha) {
      setErro(falha instanceof ApiError || falha instanceof Error ? falha.message : "Não foi possível entrar.");
    } finally {
      setSenha("");
      setEntrando(false);
    }
  }

  if (!pendente) return semSinal ? <p role="alert" className="mb-4 rounded-xl border border-laranja p-4 text-sm">
    O servidor está há mais de 45 segundos sem confirmar o player. Confira a conexão e a saída de áudio.
  </p> : null;
  return (
    <section role="alert" className="mb-4 rounded-xl border border-laranja bg-laranja/10 p-4">
      <h2 className="font-semibold text-fg">Entre novamente para continuar preparando o programa</h2>
      <p className="mt-1 text-sm text-fg/80">A sessão foi perdida. O áudio já preparado pode continuar tocando. Entre aqui sem fechar a transmissão.</p>
      <form onSubmit={entrar} className="mt-3 flex flex-wrap items-end gap-3">
        <label className="text-sm text-fg">E-mail
          <input type="email" autoComplete="username" required value={conta?.email || email} readOnly={!!conta}
            onChange={(e) => setEmail(e.target.value)} className="mt-1 block rounded-lg border border-border bg-bg px-3 py-2" />
        </label>
        <label className="text-sm text-fg">Senha
          <input type="password" autoComplete="current-password" required value={senha}
            onChange={(e) => setSenha(e.target.value)} className="mt-1 block rounded-lg border border-border bg-bg px-3 py-2" />
        </label>
        <button disabled={entrando} className="rounded-lg bg-acento px-4 py-2 font-semibold text-on-brand disabled:opacity-50">
          {entrando ? "Entrando…" : "Reconectar sessão"}
        </button>
      </form>
      {erro && <p className="mt-2 text-sm text-laranja">{erro}</p>}
    </section>
  );
}
