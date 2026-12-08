import { describe, expect, it } from "vitest";
import { comecaPorVoz, planejarSaida } from "../passagem";

describe("planejarSaida", () => {
  it("final seco, coda ou sem medida: rampa curta antes do corte", () => {
    for (const tipo of ["seco", "coda", null, undefined] as const) {
      expect(planejarSaida(200, tipo, true)).toEqual({
        fadeAPartirS: 198.5, fadeMs: 1500, seguirEmS: 200, deixarCauda: false,
      });
    }
  });

  it("fade-out com voz em seguida: segue no ponto e deixa a faixa sumir por baixo", () => {
    expect(planejarSaida(200, "fade", true)).toEqual({
      fadeAPartirS: 200, fadeMs: 2500, seguirEmS: 200, deixarCauda: true,
    });
  });

  it("fade-out com música em seguida: fade a partir do ponto e saída 1,5 s depois", () => {
    expect(planejarSaida(200, "fade", false)).toEqual({
      fadeAPartirS: 200, fadeMs: 1500, seguirEmS: 201.5, deixarCauda: false,
    });
  });
});

describe("comecaPorVoz", () => {
  const bloco = (segmento: object, audioUrl: string | null = "blob:1") =>
    ({ segmento: { fala: "Boa tarde", ...segmento }, audioUrl, audiosFalas: null });

  it("fala, vinheta e música anunciada começam por voz", () => {
    expect(comecaPorVoz(bloco({ tipo: "comentario" }))).toBe(true);
    expect(comecaPorVoz(bloco({ tipo: "vinheta", fala: "" }))).toBe(true);
    expect(comecaPorVoz(bloco({ tipo: "musica", video_id: "v" }))).toBe(true);
  });

  it("não solta a cauda sem saber o que vem, nem para música muda ou fala sobre a introdução", () => {
    expect(comecaPorVoz(null)).toBe(false);
    expect(comecaPorVoz(bloco({ tipo: "comentario" }, null))).toBe(false);
    expect(comecaPorVoz(bloco({ tipo: "musica", video_id: "v", fala: "" }))).toBe(false);
    expect(comecaPorVoz(bloco({ tipo: "musica", video_id: "v", musicas: [{ inicio_vocal_segundos: 12 }] }))).toBe(false);
  });
});
