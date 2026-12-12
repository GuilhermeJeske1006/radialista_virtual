"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import AppShell from "../../components/AppShell";
import Modal from "../../components/Modal";
import EditarRadialistaForm from "../../components/EditarRadialistaForm";
import EditarProgramaForm from "../../components/EditarProgramaForm";
import ProgramaSelector from "../../components/live/ProgramaSelector";
import PlaylistCentral from "../../components/live/PlaylistCentral";
import BibliotecaAudioPanel from "../../components/live/BibliotecaAudioPanel";
import CartwallPanel from "../../components/live/CartwallPanel";
import InteracoesPanel from "../../components/live/InteracoesPanel";
import AtendimentoOuvintesPanel from "../../components/live/AtendimentoOuvintesPanel";
import HistoricoFilaPanel from "../../components/live/HistoricoFilaPanel";
import GravacoesPrograma from "../../components/live/GravacoesPrograma";
import { apiFetch, ApiError } from "../../lib/api";
import { BibliotecaAudioItem, temAudio } from "../../lib/bibliotecaAudio";
import { CategoriaVinheta } from "../../lib/types";
import { useLiveEngine } from "../../hooks/useLiveEngine";
import InstalarAppAviso from "../../components/live/InstalarAppAviso";
import SessaoAoVivoAviso from "../../components/live/SessaoAoVivoAviso";
import { useAoVivoUnico } from "../../lib/aoVivoUnico";
import { rodandoComoApp } from "../../lib/instalarApp";
import { useExigirAssinatura } from "../../components/AssinaturaGate";

// numero de blocos seguidos sem locucao (so' cama musical) a partir do qual o alerta vira
// persistente na tela -- abaixo disso pode ser so' um solavanco pontual da ElevenLabs (ja
// coberto pelo toast transitorio em engine.erro), 1 falha isolada nao merece alarme forte.
const LIMIAR_ALERTA_FALHA_AUDIO = 3;

export default function LivePage() {
  const engine = useLiveEngine();
  const router = useRouter();
  // som bloqueado DENTRO da janela de app = atalho instalado sem manifest (ex.: pelo ngrok gratuito,
  // que entrega uma pagina de aviso no lugar do manifest) -- esse tipo nao ganha autoplay liberado
  const [emJanelaDeApp, setEmJanelaDeApp] = useState(false);
  useEffect(() => { setEmJanelaDeApp(rodandoComoApp()); }, []);

  // App instalado abriu (ou acabou de ser instalado a partir desta aba): ele assume o ao vivo e
  // esta aba do navegador sai do ar, senao a radio tocaria em dobro (ver lib/aoVivoUnico.ts).
  const pausarRef = useRef(engine.pausarPrograma);
  pausarRef.current = engine.pausarPrograma;
  useAoVivoUnico(() => {
    pausarRef.current();
    router.replace("/dashboard?app=instalado");
  });

  const { exigir, modal: modalAssinatura } = useExigirAssinatura();
  const [pulso, setPulso] = useState(false);
  const [bibliotecaItens, setBibliotecaItens] = useState<BibliotecaAudioItem[]>([]);
  const [carregandoBiblioteca, setCarregandoBiblioteca] = useState(true);
  const [erroBiblioteca, setErroBiblioteca] = useState("");
  const [categorias, setCategorias] = useState<CategoriaVinheta[]>([]);
  const [modalRadialistaId, setModalRadialistaId] = useState<number | null>(null);
  const [modalPrograma, setModalPrograma] = useState<{ radialistaId: number; programaId: number | null } | null>(
    null
  );

  function carregarBiblioteca() {
    setCarregandoBiblioteca(true);
    apiFetch<BibliotecaAudioItem[]>("/biblioteca-audio")
      .then(setBibliotecaItens)
      .catch((err) => setErroBiblioteca(err instanceof ApiError ? err.message : "Erro ao carregar biblioteca"))
      .finally(() => setCarregandoBiblioteca(false));
  }

  useEffect(() => {
    carregarBiblioteca();
    apiFetch<CategoriaVinheta[]>("/categorias-vinheta")
      .then(setCategorias)
      .catch(() => setCategorias([]));
  }, []);

  function avisarNovaInteracao() {
    setPulso(true);
    setTimeout(() => setPulso(false), 700);
  }

  const nomeLocutor = engine.radialistaSelecionado?.nome_locutor || "Radialista";

  return (
    <AppShell title="Ao vivo" maxWidthClassName="max-w-[1600px]" noAr={engine.programaAtivo}>
      <SessaoAoVivoAviso ativa={engine.programaAtivo} />
      <div id="yt-players-root" className="pointer-events-none fixed left-[-9999px] top-0 h-px w-px overflow-hidden">
        <div id="yt-live-player" />
        <div id="yt-bg-player" />
      </div>

      {engine.falhasAudioConsecutivas >= LIMIAR_ALERTA_FALHA_AUDIO && (
        <div className="mb-4 rounded-xl border border-laranja bg-laranja/10 px-4 py-3">
          <p className="text-sm font-medium text-laranja">
            A voz falhou em {engine.falhasAudioConsecutivas} blocos seguidos — o programa está no ar só com
            música, sem locução. Confira o limite financeiro em Assinatura ou fale com o suporte.
          </p>
        </div>
      )}

      <InstalarAppAviso />

      {engine.audioBloqueado && (
        <div className="mb-4 flex flex-wrap items-center gap-3 rounded-xl border border-laranja bg-laranja/10 px-4 py-3">
          <p className="text-sm font-medium text-laranja flex-1 min-w-[12rem]">
            O navegador bloqueou o som porque a página ainda não recebeu nenhum clique. Voz e música
            estão esperando — clique em qualquer lugar da página ou no botão.{" "}
            {emJanelaDeApp ? (
              <>
                Este atalho do app não liberou o som.{" "}
                <Link href="/onboarding/app" className="underline">
                  Veja como reinstalar
                </Link>
                .
              </>
            ) : (
              "Para não precisar clicar, instale o Locufy como app."
            )}
          </p>
          <button
            type="button"
            onClick={() => engine.liberarAudio()}
            className="rounded-full bg-laranja px-4 py-2.5 text-sm font-semibold text-grafite hover:opacity-90 transition-opacity"
          >
            Ativar som
          </button>
        </div>
      )}

      {(engine.erro || erroBiblioteca || engine.abaEmSegundoPlano || engine.avisoGravacao) && (
        <div className="space-y-2 mb-4">
          {engine.erro && <p className="text-sm text-laranja">{engine.erro}</p>}
          {erroBiblioteca && <p className="text-sm text-laranja">{erroBiblioteca}</p>}
          {engine.abaEmSegundoPlano && (
            <p className="text-sm text-laranja">
              Aba em segundo plano — o navegador pode pausar o ao vivo. Mantenha esta aba aberta e em foco para
              a transmissão não parar.
            </p>
          )}
          {engine.avisoGravacao && <p className="text-sm text-ciano">{engine.avisoGravacao}</p>}
        </div>
      )}

      <div className="sticky top-16 z-20 -mx-4 sm:-mx-6 px-4 sm:px-6 py-3 bg-bg/95 backdrop-blur">
        <ProgramaSelector
          radialistas={engine.radialistas}
          programasTodos={engine.programasTodos}
          carregandoProgramas={engine.carregandoProgramas}
          programaId={engine.programaId}
          programaAtivo={engine.programaAtivo}
          gerandoFala={engine.gerandoFala}
          aoVivoAtivo={engine.aoVivoAtivo}
          programaSelecionado={engine.programaSelecionado}
          radialistaSelecionado={engine.radialistaSelecionado}
          programaSelecionadoNoAr={engine.programaSelecionadoNoAr}
          onSelecionar={(opcao) => engine.selecionarPrograma(opcao)}
          onIniciar={() => exigir(() => engine.iniciarPrograma())}
          onPausar={() => engine.pausarPrograma(true)}
          onEditarRadialista={setModalRadialistaId}
          onEditarPrograma={(radialistaId, programaId) => setModalPrograma({ radialistaId, programaId })}
        />
      </div>

      {!engine.programaId ? (
        <section className="mt-5 bg-surface rounded-3xl border border-dashed border-border-strong p-10 text-center">
          {engine.radialistas.length === 0 ? (
            <>
              <p className="text-sm text-fg/65">Nenhum radialista cadastrado ainda.</p>
              <Link
                href="/radialista"
                className="mt-3 inline-flex rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-medium text-on-brand hover:bg-brand-600"
              >
                1. Criar radialista →
              </Link>
            </>
          ) : engine.programasTodos.length === 0 ? (
            <>
              <p className="text-sm text-fg/65">Nenhum programa cadastrado ainda.</p>
              <Link
                href="/programas"
                className="mt-3 inline-flex rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-medium text-on-brand hover:bg-brand-600"
              >
                2. Criar programa →
              </Link>
            </>
          ) : (
            <p className="text-sm text-fg/65">
              Selecione um programa acima para carregar os dados do radialista e liberar a transmissão.
            </p>
          )}
        </section>
      ) : (
        <div className="mt-5 grid grid-cols-1 xl:grid-cols-[280px_minmax(0,1fr)_340px] gap-5 items-start">
          {/* No celular (uma coluna), o que está tocando vem antes da biblioteca. */}
          <div className="space-y-5 order-2 xl:order-1">
            <BibliotecaAudioPanel
              itens={bibliotecaItens}
              categorias={categorias}
              carregando={carregandoBiblioteca}
              onRecarregar={carregarBiblioteca}
              programaAtivo={engine.programaAtivo}
              onInserirNaTransmissao={engine.inserirNaTransmissao}
            />
          </div>

          <div className="space-y-5 order-1 xl:order-2">
            <PlaylistCentral
              programaAtivo={engine.programaAtivo}
              musicaAtual={engine.musicaAtual}
              musicaFimSegundos={engine.musicaFimSegundos}
              estagioAtual={engine.estagioAtual}
              gerandoFala={engine.gerandoFala}
              falasPrograma={engine.falasPrograma}
              onProximaFala={engine.pularFala}
              musicPlayerRef={engine.musicPlayerRef}
              audioFalaRef={engine.audioFalaRef}
              programa={engine.programaSelecionado}
              totalFalas={engine.totalFalas}
            />
          </div>

          <div className="space-y-5 order-3">
            <CartwallPanel
              itens={bibliotecaItens.filter((i) => i.ativo && temAudio(i))}
              duckMusicaFundo={engine.duckMusicaFundo}
            />
            <InteracoesPanel
              radialistaId={engine.radialistaId}
              nomeLocutor={nomeLocutor}
              pulso={pulso}
              onNovaInteracao={avisarNovaInteracao}
            />
            <HistoricoFilaPanel radialistaId={engine.radialistaId} />
            <AtendimentoOuvintesPanel />
            <GravacoesPrograma programaId={engine.programaId} ativo={engine.programaAtivo} />
          </div>
        </div>
      )}

      <Modal open={modalRadialistaId !== null} onClose={() => setModalRadialistaId(null)} title="Editar radialista" maxWidthClassName="max-w-4xl">
        {modalRadialistaId !== null && (
          <EditarRadialistaForm
            radialistaId={modalRadialistaId}
            onSalvo={() => engine.carregarRadialistasEProgramas()}
            onAbrirPrograma={(progId) => {
              setModalPrograma({ radialistaId: modalRadialistaId, programaId: progId });
              setModalRadialistaId(null);
            }}
            onExcluido={() => {
              const excluidoId = modalRadialistaId;
              setModalRadialistaId(null);
              engine.carregarRadialistasEProgramas();
              if (engine.radialistaId === excluidoId) engine.limparRadialistaEPrograma();
            }}
          />
        )}
      </Modal>

      <Modal open={modalPrograma !== null} onClose={() => setModalPrograma(null)} title="Editar programa" maxWidthClassName="max-w-4xl">
        {modalPrograma !== null && (
          <EditarProgramaForm
            programaId={modalPrograma.programaId}
            radioConfigId={modalPrograma.radialistaId}
            onSalvo={() => engine.carregarRadialistasEProgramas()}
            onExcluido={() => {
              const excluidoId = modalPrograma.programaId;
              setModalPrograma(null);
              engine.carregarRadialistasEProgramas();
              if (excluidoId !== null && engine.programaId === excluidoId) engine.limparPrograma();
            }}
          />
        )}
      </Modal>
      {modalAssinatura}
    </AppShell>
  );
}
