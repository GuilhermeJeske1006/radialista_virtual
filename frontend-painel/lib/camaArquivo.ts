// Cama musical de arquivo próprio, com a mesma interface de volume e transporte do player do YouTube: quem faz o
// ducking e o fade não precisa saber de onde vem o som.
export function criarCamaArquivo(url: string) {
  const audio = new Audio(url);
  audio.loop = true;
  return {
    setVolume(volume: number) { audio.volume = Math.max(0, Math.min(1, volume / 100)); },
    getVolume: () => Math.round(audio.volume * 100),
    playVideo: () => audio.play(),
    stopVideo() { audio.pause(); },
  };
}

export type CamaArquivo = ReturnType<typeof criarCamaArquivo>;
