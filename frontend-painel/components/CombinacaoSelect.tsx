"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "../lib/api";
import {
  CatalogoCombinacoes,
  Combinacao,
  HorarioPrograma,
  consumoMensalEstimado,
  exibicoesPorMes,
  horasPorDia,
  nomeModelo,
  reais,
} from "../lib/combinacoes";

type Props = {
  value?: string | null;
  onChange?: (combinacao: Combinacao | null) => void;
  // Com o horário do programa, mostra a estimativa mensal dele; sem, o cenário de referência.
  programa?: HorarioPrograma | null;
  disabled?: boolean;
  // Catálogo já carregado pela tela evita buscar de novo.
  catalogo?: CatalogoCombinacoes;
};

function Modelo({ id }: { id: string }) {
  return <span translate="no">{nomeModelo(id)}</span>;
}

function Estimativa({ c, programa, horasReferencia }: { c: Combinacao; programa?: HorarioPrograma | null; horasReferencia: number }) {
  if (programa) {
    return (
      <p className="text-xs font-medium text-fg tabular-nums">
        Este programa: ≈ {reais(consumoMensalEstimado(c, programa))}/mês de uso (
        {horasPorDia(programa).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} h ×{" "}
        {programa.data_especifica ? "1 exibição" : `~${Math.round(exibicoesPorMes(programa))} exibições`})
      </p>
    );
  }
  if (c.preco_mes_referencia_brl == null) return null;
  return (
    <p className="text-xs font-medium text-fg tabular-nums">
      Programa de 1 h por dia: ≈ {reais(c.preco_mes_referencia_brl)}/mês de uso ({horasReferencia} h no mês)
    </p>
  );
}

function Custo({ c }: { c: Combinacao }) {
  const partes = c.custo_hora_brl;
  if (!partes && c.preco_mil_caracteres_brl == null) return null;
  return (
    <details className="group rounded-lg bg-fg/5 px-3 py-2 text-xs text-fg/80">
      <summary className="cursor-pointer font-medium text-fg hover:text-acento-claro">Ver composição do custo</summary>
      <div className="mt-2 space-y-2">
        {partes && (
          <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-0.5 tabular-nums">
            <dt>Texto do radialista (<Modelo id={c.modelo_texto} />)</dt>
            <dd className="text-right">{reais(partes.texto)}/h</dd>
            <dt>Classificações automáticas (tom, tema, músicas)</dt>
            <dd className="text-right">{reais(partes.classificacao)}/h</dd>
            <dt>Voz (<Modelo id={c.modelo_voz} />)</dt>
            <dd className="text-right">{reais(partes.voz)}/h</dd>
            <dt className="font-semibold text-fg">Total por hora de programa</dt>
            <dd className="text-right font-semibold text-fg">{reais(c.preco_hora_brl)}</dd>
          </dl>
        )}
        {c.preco_mil_caracteres_brl != null && (
          <p className="tabular-nums">Voz: {reais(c.preco_mil_caracteres_brl)} por mil caracteres (≈ 1 minuto de fala).</p>
        )}
      </div>
    </details>
  );
}

export default function CombinacaoSelect({ onChange, programa, catalogo: catalogoInicial }: Props) {
  const [catalogo, setCatalogo] = useState<CatalogoCombinacoes | null>(catalogoInicial ?? null);
  const [erro, setErro] = useState(false);

  useEffect(() => {
    let ativo = true;
    function carregado(c: CatalogoCombinacoes) {
      setCatalogo(c);
      onChange?.(c.combinacoes[0] ?? null);
    }
    if (catalogoInicial) {
      carregado(catalogoInicial);
      return;
    }
    apiFetch<CatalogoCombinacoes>("/billing/combinacoes")
      .then((c) => ativo && carregado(c))
      .catch(() => ativo && setErro(true));
    return () => {
      ativo = false;
    };
    // Carrega uma vez ao montar.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (erro) {
    return (
      <p role="status" className="text-xs text-fg/65">
        Não foi possível carregar o preço do locutor. O radialista será gerado com a configuração padrão.
      </p>
    );
  }
  if (!catalogo) {
    return <p role="status" className="text-xs text-fg/65">Carregando o plano de locução…</p>;
  }
  const plano = catalogo.combinacoes[0];
  if (!plano) {
    return (
      <p role="status" className="text-xs text-fg/65">
        O preço do locutor aparece após a publicação das tarifas. O radialista usa a configuração padrão.
      </p>
    );
  }

  const horasReferencia = catalogo.horas_mes_referencia ?? 30;
  return (
    <section aria-label="Seu plano de locução" className="@container space-y-2 rounded-xl border border-acento-claro bg-acento/5 p-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <h3 className="text-sm font-semibold text-fg">Locutor {plano.nome}</h3>
        <span className="text-sm font-semibold text-fg tabular-nums">≈ {reais(plano.preco_hora_brl)} / hora de programa</span>
      </div>
      <p className="text-xs text-fg/65">
        Texto: <Modelo id={plano.modelo_texto} /> · Voz: <Modelo id={plano.modelo_voz} />
      </p>
      <p className="text-xs text-fg/80">{plano.descricao}</p>
      <Estimativa c={plano} programa={programa} horasReferencia={horasReferencia} />
      {plano.por_perfil && plano.por_perfil.length > 1 && (
        <div className="rounded-lg bg-fg/5 px-3 py-2 text-xs text-fg/80">
          <p className="font-medium text-fg">Preço por hora, conforme o tipo de programa</p>
          <ul className="mt-1 space-y-0.5 tabular-nums">
            {plano.por_perfil.map((perfil) => (
              <li key={perfil.id}>
                {perfil.nome}: ≈ {reais(perfil.preco_hora_brl)} por hora (≈ {perfil.minutos_fala_por_hora.toLocaleString("pt-BR")} min de fala)
              </li>
            ))}
          </ul>
        </div>
      )}
      <Custo c={plano} />
      <p className="text-xs text-fg/65">
        {catalogo.premissas} Você paga só pelo uso, sem mensalidade.
      </p>
    </section>
  );
}
