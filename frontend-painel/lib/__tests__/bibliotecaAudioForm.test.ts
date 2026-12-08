import { describe, expect, it } from "vitest";
import {
  TAMANHO_MAXIMO_AUDIO_BYTES,
  dadosFormPatrocinadoresLote,
  dadosFormVinheta,
  dadosFormVinhetaLote,
  formatarTamanhoArquivo,
  validarArquivosAudio,
} from "../bibliotecaAudio";

const base = { nome: "Abertura", categoria_id: 4, cor: "#e8a33d", ordem: 2, ativo: true, uso: "promocao" as const };
const arquivo = new File(["mp3"], "abertura.mp3", { type: "audio/mpeg" });

describe("dadosFormVinheta", () => {
  it("criação manda o áudio em `arquivos`, o campo que o POST /biblioteca-audio exige", () => {
    const dados = dadosFormVinheta({ ...base, arquivo }, true);
    expect(dados.getAll("arquivos")).toHaveLength(1);
    expect((dados.get("arquivos") as File).name).toBe("abertura.mp3");
    expect(dados.has("arquivo")).toBe(false);
  });

  it("edição troca o áudio pelo campo `arquivo` do PUT, e sem arquivo não manda nenhum", () => {
    const comArquivo = dadosFormVinheta({ ...base, arquivo }, false);
    expect((comArquivo.get("arquivo") as File).name).toBe("abertura.mp3");
    expect(comArquivo.has("arquivos")).toBe(false);
    const semArquivo = dadosFormVinheta({ ...base, arquivo: null }, false);
    expect(semArquivo.has("arquivo")).toBe(false);
  });

  it("manda nome, categoria, cor, ordem, ativo e uso", () => {
    const dados = dadosFormVinheta({ ...base, arquivo: null }, false);
    expect(Object.fromEntries(dados.entries())).toEqual({
      nome: "Abertura", categoria_id: "4", cor: "#e8a33d", ordem: "2", ativo: "true", uso: "promocao",
    });
  });

  it("sem categoria e sem cor não manda os campos", () => {
    const dados = dadosFormVinheta({ ...base, categoria_id: null, cor: "", arquivo: null }, false);
    expect(dados.has("categoria_id")).toBe(false);
    expect(dados.has("cor")).toBe(false);
  });
});

describe("lote de áudios", () => {
  it("valida extensões, tamanho máximo e arquivos vazios", () => {
    const okMp3 = new File(["abc"], "vinheta.MP3", { type: "audio/mpeg" });
    const okWav = new File(["abc"], "efeito.wav", { type: "audio/wav" });
    const vazio = new File([], "vazio.mp3", { type: "audio/mpeg" });
    const invalido = new File(["x"], "roteiro.pdf", { type: "application/pdf" });
    const grande = new File([new Uint8Array(TAMANHO_MAXIMO_AUDIO_BYTES + 1)], "enorme.ogg", { type: "audio/ogg" });

    const { validos, rejeitados } = validarArquivosAudio([okMp3, okWav, vazio, invalido, grande]);
    expect(validos.map((f) => f.name)).toEqual(["vinheta.MP3", "efeito.wav"]);
    expect(rejeitados).toHaveLength(3);
    expect(rejeitados[0].motivo).toContain("vazio");
    expect(rejeitados[1].motivo).toContain("formato");
    expect(rejeitados[2].motivo).toContain("15MB");
  });

  it("monta FormData de lote para biblioteca e patrocinadores", () => {
    const f1 = new File(["a"], "v1.mp3", { type: "audio/mpeg" });
    const f2 = new File(["b"], "v2.mp3", { type: "audio/mpeg" });

    const dadosVinhetas = dadosFormVinhetaLote([f1, f2], { categoria_id: 7, nome: "Ignorado em lote", uso: "promocao" });
    expect(dadosVinhetas.getAll("arquivos")).toHaveLength(2);
    expect(dadosVinhetas.has("nome")).toBe(false);
    expect(dadosVinhetas.get("categoria_id")).toBe("7");
    expect(dadosVinhetas.get("uso")).toBe("promocao");

    const dadosComerciais = dadosFormPatrocinadoresLote([f1, f2], 9);
    expect(dadosComerciais.getAll("arquivos")).toHaveLength(2);
    expect(dadosComerciais.get("categoria_id")).toBe("9");
  });

  it("formata tamanho de arquivo em B, KB e MB", () => {
    expect(formatarTamanhoArquivo(500)).toBe("500 B");
    expect(formatarTamanhoArquivo(2048)).toBe("2 KB");
    expect(formatarTamanhoArquivo(1.5 * 1024 * 1024)).toBe("1,5 MB");
  });
});
