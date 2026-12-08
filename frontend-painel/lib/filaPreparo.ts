/** Mantém a escrita em ordem e sobrepõe a preparação do áudio dos próximos blocos. */
export class FilaPreparo<Contexto, Texto, Preparado> {
  private fila: {
    pronto: Promise<Preparado | null>; texto: Promise<Texto | null>; contaNaAntecedencia: boolean; preparado?: Preparado | null;
  }[] = [];
  private contexto: Promise<Contexto | null>;
  private cancelada = false;
  // Textos gerados (ou em geração) que ainda não chegaram a quem toca.
  private naoEntregues = new Set<Promise<Texto | null>>();

  constructor(
    contextoInicial: Contexto,
    private readonly etapas: {
      gerarTexto: (contexto: Contexto) => Promise<Texto>;
      prepararAudio: (texto: Texto, contexto: Contexto) => Promise<Preparado>;
      avancar: (contexto: Contexto, texto: Texto) => Contexto | null;
      descartar: (preparado: Preparado) => void;
      contaNaAntecedencia?: (texto: Texto) => boolean;
      aoCancelar?: (texto: Texto) => void;
    },
    private readonly antecedencia = 2,
  ) {
    this.contexto = Promise.resolve(contextoInicial);
  }

  get ativa() { return !this.cancelada; }

  preencher() {
    if (this.cancelada) return;
    // Vinhetas continuam na ordem de reprodução, mas não ocupam a reserva de
    // próximas falas. O teto impede preparar um roteiro inteiro só de vinhetas.
    const limiteBlocos = Math.max(12, this.antecedencia);
    while (this.fila.filter((entrada) => entrada.contaNaAntecedencia).length < this.antecedencia
      && this.fila.length < limiteBlocos) {
      const contexto = this.contexto;
      const texto = contexto.then((base) =>
        base === null || this.cancelada ? null : this.etapas.gerarTexto(base),
      );
      // O próximo texto depende do roteiro anterior, mas não da sua voz ou pós-produção.
      this.contexto = Promise.all([contexto, texto]).then(([base, gerado]) =>
        base === null || gerado === null || this.cancelada ? null : this.etapas.avancar(base, gerado),
      );
      const pronto = Promise.all([contexto, texto]).then(async ([base, gerado]) => {
        if (base === null || gerado === null || this.cancelada) return null;
        const preparado = await this.etapas.prepararAudio(gerado, base);
        if (this.cancelada) {
          this.etapas.descartar(preparado);
          return null;
        }
        return preparado;
      });
      // Uma rejeição inesperada só chega ao consumidor na vez deste bloco, sem
      // unhandled rejection enquanto outro conteúdo ainda está tocando.
      this.contexto.catch(() => {});
      pronto.catch(() => {});
      const entrada: (typeof this.fila)[number] = { pronto, texto, contaNaAntecedencia: true };
      pronto.then((preparado) => { entrada.preparado = preparado; }).catch(() => {});
      this.naoEntregues.add(texto);
      this.fila.push(entrada);
      texto.then((gerado) => {
        if (gerado !== null && !this.cancelada && this.etapas.contaNaAntecedencia?.(gerado) === false) {
          entrada.contaNaAntecedencia = false;
          // Avança assim que reconhece a vinheta, sem esperar baixar seu áudio.
          this.preencher();
        }
      }).catch(() => {});
    }
  }

  /** O próximo bloco, se já está pronto -- só olha, não retira. */
  espiar(): Preparado | null {
    return this.cancelada ? null : this.fila[0]?.preparado ?? null;
  }

  retirar(): Promise<Preparado | null> {
    if (this.cancelada) return Promise.resolve(null);
    this.preencher();
    const proximo = this.fila.shift()!;
    this.preencher();
    return proximo.pronto.then((preparado) => {
      if (preparado !== null) this.naoEntregues.delete(proximo.texto);
      return preparado;
    });
  }

  cancelar() {
    this.cancelada = true;
    for (const { pronto } of this.fila) {
      // Resultados que já estavam prontos também precisam liberar seus arquivos.
      // Os ainda em andamento são descartados na própria etapa prepararAudio.
      pronto.then((preparado) => {
        if (preparado !== null) this.etapas.descartar(preparado);
      }).catch(() => {});
    }
    this.fila = [];
    // O que já foi gerado e não vai tocar é avisado a quem preparou (libera as reservas no servidor).
    for (const texto of this.naoEntregues) {
      texto.then((gerado) => {
        if (gerado !== null) this.etapas.aoCancelar?.(gerado);
      }).catch(() => {});
    }
    this.naoEntregues.clear();
  }
}
