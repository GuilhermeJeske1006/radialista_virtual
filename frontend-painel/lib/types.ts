import type { Combinacao } from "./combinacoes";

export type Radialista = {
  id: number;
  ativo: boolean;
  nome_locutor: string;
  personalidade: string;
  biografia: string;
  tracos_marcantes: string[];
  fatos_do_dia: string[];
  voz_id: string | null;
  timezone: string;
  resposta_automatica_whatsapp: boolean;
};

export const RADIALISTA_VAZIO: Omit<Radialista, "id" | "ativo"> = {
  nome_locutor: "",
  personalidade: "",
  biografia: "",
  tracos_marcantes: [],
  fatos_do_dia: [],
  voz_id: null,
  timezone: "America/Sao_Paulo",
  resposta_automatica_whatsapp: false,
};

// Conhecimento local estruturado do lugar onde a radio fica -- dado de configuracao
// preenchido manualmente pelo dono da radio, nunca gerado por IA (ver backend
// app/config/router.py::ConhecimentoLocal e app/models/account.py::Account.conhecimento_local).
export type ConhecimentoLocal = {
  // Bairro onde a radio fica: o "aqui" do locutor. Vazio = o backend tira do endereco.
  bairro_sede: string;
  bairros: string[];
  pontos_referencia: string[];
  eventos_recorrentes: string[];
  expressoes_regionais: string[];
  gentilico: string;
};

export const CONHECIMENTO_LOCAL_VAZIO: ConhecimentoLocal = {
  bairro_sede: "",
  bairros: [],
  pontos_referencia: [],
  eventos_recorrentes: [],
  expressoes_regionais: [],
  gentilico: "",
};

// Historia, rotina real e grade da radio -- dado de configuracao preenchido manualmente, nunca
// gerado por IA (ver backend app/config/router.py::BibliaRadio e Account.biblia_radio).
export type BibliaRadio = {
  historia: string;
  rotina: string[];
  programas_grade: string[];
  equipe: string[];
  habitos_trabalho: string[];
};

export const BIBLIA_RADIO_VAZIA: BibliaRadio = {
  historia: "",
  rotina: [],
  programas_grade: [],
  equipe: [],
  habitos_trabalho: [],
};

export type RadioPerfil = {
  nome_radio: string;
  slogan: string;
  frequencia: string;
  telefone: string;
  endereco: string;
  cidade: string;
  tipo_radio: string;
  conhecimento_local: ConhecimentoLocal;
  biblia_radio: BibliaRadio;
  // F9: glossário de pronúncia da rádio (termo -> como soa); a voz sobrescreve o mesmo termo.
  glossario_pronuncia?: Record<string, string>;
};

export type RadioConta = RadioPerfil & {
  wuzapi_token: string | null;
};

export const RADIO_PERFIL_VAZIO: RadioPerfil = {
  nome_radio: "",
  slogan: "",
  frequencia: "",
  telefone: "",
  endereco: "",
  cidade: "",
  tipo_radio: "",
  conhecimento_local: CONHECIMENTO_LOCAL_VAZIO,
  biblia_radio: BIBLIA_RADIO_VAZIA,
  glossario_pronuncia: {},
};

// Catalogo fechado de tipos de radio -- ver backend/app/llm/tipos_radio.py (fonte da
// verdade), buscado via GET /config/tipos-radio pra nao duplicar a lista aqui.
export type TipoRadio = { value: string; label: string };

export type ConfiguracaoIA = {
  radialista: Radialista;
  programa: Programa;
  // Combinação texto + voz com que o locutor foi gerado (null = modelos padrão).
  combinacao?: Combinacao | null;
  // Preço já medido desta geração; null com a medição desligada.
  custo_geracao_brl?: number | null;
};

export type Voz = {
  voz_id: string;
  nome: string;
  genero: string;
  descricao: string;
  // Estilos de programa em que a voz soa bem (backend/app/tts/voices.py::PERFIS_VOZ).
  perfis?: string[];
  perfis_rotulos?: string[];
  preview_url?: string | null;
};

export type VozClonada = {
  id: number;
  nome: string;
  voz_id: string;
  preview_url?: string | null;
  categoria?: string;
  requer_verificacao?: boolean;
  qualidade?: QualidadeVoz | null;
};

export type QualidadeVoz = {
  duracao_segundos: number;
  fala_segundos: number;
  clipping_percentual: number;
  avisos: string[];
};

export type ConfiguracaoVoz = {
  perfil: "atual" | "natural";
  formato: "mp3_44100_128" | "mp3_44100_192";
  pronuncias: Record<string, string>;
  categoria: string;
  idioma: string | null;
  sotaque: string | null;
  requer_verificacao: boolean;
};

// Persona do programa (F7). Escalas 1 a 5; exemplos: no máximo 5, até 280 caracteres cada.
export type Persona = {
  proximidade: number;
  formalidade: number;
  energia: number;
  humor: number;
  ritmo: number;
  exemplos: string[];
  girias?: "automatico" | "evitar" | "moderadas" | "frequentes";
  orientacoes?: string;
};

export const PERSONA_MAX_EXEMPLOS = 5;
export const PERSONA_MAX_CARACTERES_EXEMPLO = 280;
export const PERSONA_MAX_ORIENTACOES = 1200;

export const PERSONA_PADRAO: Persona = {
  proximidade: 3,
  formalidade: 3,
  energia: 3,
  humor: 3,
  ritmo: 3,
  exemplos: [],
  girias: "automatico",
  orientacoes: "",
};

export type Programa = {
  id: number;
  radio_config_id: number;
  nome: string;
  descricao: string;
  dias_semana: number[];
  data_especifica: string | null;
  horario_inicio: string;
  horario_fim: string;
  ativo: boolean;

  tom: string;
  topicos_permitidos: string[];
  topicos_proibidos: string[];
  mensagem_saudacao: string;
  mensagem_recusa: string;
  limite_mensagens_hora: number;

  estrutura_blocos: string[];
  // Id do formato do catálogo (F6, backend app/live/formatos.py; lista em GET /config/formatos). O backend
  // aceita só os implementados e os aliases (`musical_companhia` → `musical_adulto`) e ecoa o valor gravado;
  // o painel exibe o canônico (lib/formatoPrograma.ts) e só grava o canônico quando o usuário troca.
  perfil_programacao?: string;
  ia_pode_adicionar_blocos: boolean;

  generos_musicais: string[];
  musicas_permitidas: string[];
  musicas_bloqueadas: string[];
  criterios_busca_musicas: string;
  musica_fundo_escolhida: string;

  assuntos_ao_vivo: string[];
  quadros_fixos: Record<string, string[]>;
  feriados_municipais: FeriadoMunicipal[];
  tipos_noticias: string[];
  fontes_noticias: string[];

  pode_pesquisar: boolean;
  fontes_pesquisa: string[];
  instrucoes_pesquisa: string;

  // Preset de criação e dosagem de notícia (ver backend app/models/programa.py::Programa) --
  // "perfil" só orienta os campos preenchidos na criação, não trava nada em runtime; o usuário
  // continua livre pra editar o resto do programa manualmente depois.
  perfil?: "musical" | "jornalismo" | "esportivo" | "variedades" | "religioso" | "comunitario";
  dose_noticia?: "nenhuma" | "pitada" | "equilibrada" | "jornalistica";

  // Ver Fase A/H do plano-assuntos.md (backend app/models/programa.py::Programa) -- ambos
  // opcionais, alimentam o banco de assuntos (matcher/reserva). publico_alvo vazio = o sistema
  // deriva um briefing observado (horário, gênero, cidade, pedido do público) em vez de travar.
  publico_alvo?: string;
  densidade_assunto?: "leve" | "equilibrada" | "informado";

  // Persona do programa (F7, backend app/live/persona.py): cinco escalas 1-5 e até 5 exemplos
  // aprovados de fala. null = sem persona: o ao vivo segue como antes.
  persona?: Persona | null;

  // Relógio da hora (F1 do plano de melhoria de rádio, backend app/live/relogio.py). null = sem
  // relógio: o ao vivo segue a estrutura_blocos. Gravado por rota própria (PUT/DELETE
  // /config/programas/{id}/relogio); o PUT do programa ignora este campo.
  relogio_hora?: RelogioHora | null;
};

export type NaturezaEventoRelogio = "obrigatorio" | "ajustavel" | "reserva";

export type EventoRelogio = {
  inicio_s: number;
  duracao_s: number;
  tipo: string;
  rotulo: string;
  natureza: NaturezaEventoRelogio;
  hard_time: boolean;
};

export type RelogioHora = {
  versao: 1;
  preset: "A" | "B" | "C" | null;
  eventos: EventoRelogio[];
  em_feriado: "mesmo" | "sem_intervalos" | "sem_relogio";
  preferir_abertura_vinculada?: boolean;
};

export type TotaisRelogio = { musica_s: number; fala_s: number; intervalo_s: number };

// GET /config/relogios/presets (hipóteses de projeto da pesquisa §9).
export type PresetRelogio = {
  id: "A" | "B" | "C";
  nome: string;
  descricao: string;
  fonte: string;
  nota?: string;
  relogio: RelogioHora;
  totais: TotaisRelogio;
};

// GET /config/formatos (F6): catálogo de formatos radiofônicos, inclusive os ainda não implementados
// (`implementado: false`, fora do select). Fonte da verdade: backend app/live/formatos.py.
export type FormatoPrograma = {
  id: string;
  nome: string;
  promessa: string;
  conteudo: string;
  conducao: string;
  unidade_principal: string;
  roteiro_padrao: string[];
  relogio_padrao: "A" | "B" | "C" | null;
  ia_pode_adicionar_blocos: boolean;
  participacao: string;
  temas_revisao: string[];
  reorientacao_s: number | null;
  aliases: string[];
  implementado: boolean;
  requer: string;
};

// Um gancho de conversa ja' casado com este programa (ver backend app/topics/router.py) --
// "Pauta do dia": visibilidade/controle editorial sobre o que o pipeline preparou (ver
// app/topics/matcher.py) pro bloco de comentário deste programa.
export type AssuntoPauta = {
  id: number; // id do casamento (AssuntoPrograma) -- usar pra fixar/descartar.
  assunto_id: number;
  titulo: string;
  gancho: string;
  fatos: string[];
  tags: string[];
  origem: string;
  score: number;
  ponte: string;
  eixos_sugeridos: string[];
  validade_ate: string | null;
};

// Feriado municipal cadastrado manualmente (ver backend app/config/router.py::FeriadoMunicipal
// e app/models/programa.py::Programa.feriados_municipais) -- data no formato "MM-DD".
export type FeriadoMunicipal = {
  data: string;
  nome: string;
};

export const PROGRAMA_VAZIO: Omit<Programa, "id" | "radio_config_id"> = {
  nome: "",
  descricao: "",
  dias_semana: [],
  data_especifica: null,
  horario_inicio: "08:00:00",
  horario_fim: "10:00:00",
  ativo: true,

  tom: "informal e descontraido, como um locutor de radio local conversando com o ouvinte",
  topicos_permitidos: [],
  topicos_proibidos: [],
  mensagem_saudacao: "E ai! No que posso ajudar?",
  mensagem_recusa: "Desculpa, nao posso falar sobre isso por aqui. Bora falar de outro assunto?",
  limite_mensagens_hora: 10,

  estrutura_blocos: [],
  perfil_programacao: "padrao",
  ia_pode_adicionar_blocos: true,

  generos_musicais: [],
  musicas_permitidas: [],
  musicas_bloqueadas: [],
  criterios_busca_musicas:
    "Priorizar musicas alinhadas ao perfil da radio, evitar letras explicitas e variar artistas.",
  musica_fundo_escolhida: "",

  assuntos_ao_vivo: [],
  quadros_fixos: {},
  feriados_municipais: [],
  tipos_noticias: [],
  fontes_noticias: [],

  pode_pesquisar: false,
  fontes_pesquisa: [],
  instrucoes_pesquisa:
    "Consultar apenas fontes permitidas, confirmar data da noticia e avisar quando nao houver certeza.",

  perfil: "musical",
  dose_noticia: "jornalistica",
  publico_alvo: "",
  densidade_assunto: "leve",
  persona: null,
};

// Proposta de radialista+programa gerada via IA, ainda NAO gravada -- ver backend
// app/config/router.py POST /radialistas/gerar-ia/preview (Fase 2 do plano de melhoria).
// campos_corrigidos lista campos que vieram com erro de validacao e caíram pra um default
// seguro (o reparo via LLM falhou) -- vale destacar pro usuario revisar antes de confirmar.
export type ConfiguracaoIAPreview = {
  radialista: Omit<Radialista, "id" | "ativo">;
  programa: Omit<Programa, "id" | "radio_config_id">;
  campos_corrigidos: string[];
  avisos: string[];
  // Id do registro de loop de aprendizado (ver Fase 10 do plano de melhoria) -- devolva em
  // POST /gerar-ia/commit (campo geracao_id) pra fechar o loop.
  geracao_id: number | null;
  combinacao?: Combinacao | null;
  custo_geracao_brl?: number | null;
};

export type ProgramaIAPreview = {
  programa: Omit<Programa, "id" | "radio_config_id">;
  campos_corrigidos: string[];
  avisos: string[];
  geracao_id: number | null;
};

// Vinculo de um radialista a um programa (dono ou co-apresentador), com papel e
// comportamento proprios do programa -- ver backend/app/models/programa_radialista.py.
export type RadialistaPrograma = {
  radio_config_id: number;
  nome_locutor: string;
  voz_id: string | null;
  papel: string;
  comportamento: string;
  e_dono: boolean;
  papel_bancada?: PapelBancada | null;
};

// F13: papel fixo na bancada (ver backend app/live/bancada.py). null = sem papel.
export const PAPEIS_BANCADA = [
  { valor: "mediador", rotulo: "Mediador" },
  { valor: "comentarista", rotulo: "Comentarista" },
  { valor: "contraponto", rotulo: "Contraponto" },
] as const;
export type PapelBancada = (typeof PAPEIS_BANCADA)[number]["valor"];

export const PAPEIS_SUGERIDOS = ["Co-apresentador", "Comentarista", "Repórter convidado"];

export function normalizarPrograma(p: Programa): Programa {
  return {
    ...p,
    perfil_programacao: p.perfil_programacao ?? "padrao",
    topicos_permitidos: p.topicos_permitidos ?? [],
    topicos_proibidos: p.topicos_proibidos ?? [],
    estrutura_blocos: p.estrutura_blocos ?? [],
    generos_musicais: p.generos_musicais ?? [],
    musicas_permitidas: p.musicas_permitidas ?? [],
    musicas_bloqueadas: p.musicas_bloqueadas ?? [],
    assuntos_ao_vivo: p.assuntos_ao_vivo ?? [],
    quadros_fixos: p.quadros_fixos ?? {},
    feriados_municipais: p.feriados_municipais ?? [],
    tipos_noticias: p.tipos_noticias ?? [],
    fontes_noticias: p.fontes_noticias ?? [],
    fontes_pesquisa: p.fontes_pesquisa ?? [],
    perfil: p.perfil ?? "musical",
    dose_noticia: p.dose_noticia ?? "jornalistica",
    publico_alvo: p.publico_alvo ?? "",
    densidade_assunto: p.densidade_assunto ?? "leve",
    persona: p.persona ?? null,
    relogio_hora: p.relogio_hora ?? null,
  };
}

export const DIAS_SEMANA_LABEL = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];

// Valores (`value`) casam com os tipos de bloco reconhecidos pelo motor do ao vivo
// (backend app/live/router.py) -- so nesses tipos o sistema busca musica de verdade,
// atende fila de pedidos do WhatsApp e ajusta prosodia automaticamente. Blocos digitados
// livremente (fora desse preset) funcionam como falas genericas, sem esse comportamento extra.
export const BLOCOS_PRESET: { value: string; label: string }[] = [
  { value: "retomada", label: "Retomada" },
  { value: "identificacao", label: "Identificação curta" },
  { value: "abertura", label: "Abertura" },
  { value: "musica", label: "Música" },
  { value: "comentario", label: "Comentário" },
  { value: "noticia", label: "Notícia" },
  { value: "escalada", label: "Escalada (manchetes)" },
  { value: "giro", label: "Giro de notícias" },
  { value: "servico", label: "Serviço (trânsito/tempo)" },
  { value: "plantao", label: "Plantão" },
  { value: "reporter", label: "Notícia em dupla (repórter)" },
  { value: "chamada_ouvinte", label: "Chamada ao ouvinte" },
];

// Sequência sugerida pro perfil "jornalismo" (ver Fase 4 do plano de jornalismo) -- espelha
// backend app/llm/config_generator.py; usada só como ponto de partida editável, igual
// ROTEIRO_MUSICAL em lib/formatoPrograma.ts.
export const ROTEIRO_JORNALISMO = [
  "abertura", "escalada", "noticia", "noticia", "servico", "comentario", "chamada_ouvinte", "giro",
];

const PATROCINADOR_BLOCO_RE = /^patrocinador:(\d+)$/;
const VINHETA_BLOCO_RE = /^vinheta:(\d+)$/;
const VINHETA_SLOT_LABELS: Record<string, string> = {
  "vinheta:abertura": "Vinheta: Abertura (rotação)",
  "vinheta:passagem": "Vinheta: Passagem (rotação)",
  "vinheta:ida_intervalo": "Vinheta: Ida de intervalo (rotação)",
  "vinheta:volta_intervalo": "Vinheta: Volta de intervalo (rotação)",
};

// Recebe opcionalmente mapas id -> nome (patrocinadores/vinhetas da conta) pra resolver o
// label de blocos "patrocinador:<id>"/"vinheta:<id>"/"vinheta:<papel>" -- ver
// EstruturaBlocosInput.tsx e GradeProgramacaoForm.tsx.
export function rotuloBloco(
  tipo: string,
  patrocinadores?: Record<number, string>,
  vinhetas?: Record<number, string>
): string {
  if (VINHETA_SLOT_LABELS[tipo]) {
    return VINHETA_SLOT_LABELS[tipo];
  }
  const matchPatrocinador = tipo.match(PATROCINADOR_BLOCO_RE);
  if (matchPatrocinador) {
    const id = Number(matchPatrocinador[1]);
    const nome = patrocinadores?.[id];
    return nome ? `Patrocinador: ${nome}` : `Patrocinador #${id}`;
  }
  const matchVinheta = tipo.match(VINHETA_BLOCO_RE);
  if (matchVinheta) {
    const id = Number(matchVinheta[1]);
    const nome = vinhetas?.[id];
    return nome ? `Vinheta: ${nome}` : `Vinheta #${id}`;
  }
  return BLOCOS_PRESET.find((b) => b.value === tipo)?.label ?? tipo;
}

// Fonte de apuração de notícia (feed RSS de órgão oficial/imprensa/assessoria) -- ver backend
// app/models/fonte_noticia.py e app/config/router.py (CRUD /config/fontes-noticia). Sem
// url_feed, a fonte fica de fora da coleta do worker (ver app/news/worker.py).
export type FonteNoticia = {
  id: number;
  nome: string;
  url_feed: string;
  tipo: "oficial" | "imprensa" | "assessoria";
  peso: number;
  ativa: boolean;
};

export const FONTE_NOTICIA_VAZIA: Omit<FonteNoticia, "id"> = {
  nome: "",
  url_feed: "",
  tipo: "imprensa",
  peso: 1,
  ativa: true,
};

export type Patrocinador = {
  id: number;
  nome: string;
  categoria_id: number | null;
  tipo_conteudo: "texto" | "audio";
  texto?: string | null;
  audio_nome_original?: string | null;
  duracao_segundos?: number | null;
  voz_id?: string | null;
  ativo: boolean;
};

// Categoria de vinhetagem da conta -- agrupa vinhetas (BibliotecaAudioItem) e propagandas
// (Patrocinador) na tela /vinhetagem. Ver backend/app/models/categoria_vinheta.py.
export type CategoriaVinheta = {
  id: number;
  nome: string;
  tipo: "biblioteca" | "propaganda";
};

export type Conta = {
  id: number;
  nome: string;
  email: string;
  role: "admin" | "membro";
  plano_status: string;
  plano: string;
  criado_em: string;
  tem_radio_config: boolean;
  // Conta isenta de cobrança de IA (ver backend app/auth/router.py::ContaResponse) --
  // gera sem assinatura ativa, então o painel não pede checkout.
  cobranca_isenta?: boolean;
};

export type UsuarioEquipe = {
  id: number;
  nome: string;
  email: string;
  role: "admin" | "membro";
  ativo: boolean;
  criado_em: string;
};

export type ConviteEquipe = {
  id: number;
  email: string;
  role: "admin" | "membro";
  expira_em: string;
  criado_em: string;
  email_enviado: boolean;
};

// Painel admin do sistema -- perfil isolado (SuperAdmin), sem relacao com Usuario/Account,
// ver backend/app/admin_sistema/.
export type SuperAdminConta = {
  id: number;
  nome: string;
  email: string;
};

export type AdminOverview = {
  total_empresas: number;
  por_status: Record<string, number>;
  por_plano: Record<string, number>;
  novas_empresas_30_dias: number;
  total_usuarios_ativos: number;
  mensagens_30_dias: number;
  mrr_planos: number;
  mrr_agentes_extras: number;
};

export type AdminEmpresa = {
  id: number;
  nome_radio: string;
  email_admin: string | null;
  plano: string;
  plano_status: string;
  criado_em: string;
  usuarios_ativos: number;
  agentes: number;
};

export type AdminEmpresasPaginadas = {
  empresas: AdminEmpresa[];
  pagina: number;
  tamanho_pagina: number;
  total: number;
  total_paginas: number;
};

export type AdminUsuarioDaEmpresa = {
  id: number;
  nome: string;
  email: string;
  role: "admin" | "membro";
  ativo: boolean;
};

export type AdminEmpresaDetalhe = AdminEmpresa & {
  slogan: string;
  frequencia: string;
  cidade: string;
  tipo_radio: string;
  mensagens_mes: number;
  usuarios: AdminUsuarioDaEmpresa[];
};

export type Notificacao = {
  id: number;
  tipo: string;
  titulo: string;
  mensagem: string;
  link: string | null;
  lida: boolean;
  criado_em: string;
};

// F11 item 3: peça de reserva (ver backend app/live/pecas_reserva.py). Só as aprovadas entram no ar.
export const TIPOS_RESERVA = [
  { valor: "convidado", rotulo: "Convidado não veio" },
  { valor: "fonte", rotulo: "Fonte indisponível" },
  { valor: "pedido", rotulo: "Pedido não atendido" },
  { valor: "audio", rotulo: "Áudio falhou" },
  { valor: "estouro", rotulo: "Estouro de horário" },
] as const;
export type TipoReserva = (typeof TIPOS_RESERVA)[number]["valor"];
export type PecaReserva = { id: number; tipo: TipoReserva; texto: string; aprovada: boolean };

// F12: fala que aguarda decisão humana (ver backend app/live/revisao.py).
export type FalaRevisao = {
  id: number;
  categoria: string;
  texto: string;
  rota: string;
  motivo: string;
  estado: string;
  criado_em: string;
  prazo_em: string | null;
};

// F14: corte do as-run (ver backend app/live/cortes.py).
export type CorteAsRun = { ordem_inicio: number; ordem_fim: number; eventos: number; tipos: string[] };
