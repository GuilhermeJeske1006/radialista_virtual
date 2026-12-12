const path = require("node:path");
const { randomUUID } = require("node:crypto");

function urlDoPainel(args) {
  const argumento = args.find(a => a.startsWith("--url="));
  const url = new URL(argumento ? argumento.slice(6) : "https://app.locufybr.com/live");
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
  if (url.username || url.password || (url.protocol !== "https:" && !(local && url.protocol === "http:"))) {
    throw new Error("Use HTTPS para o painel ou HTTP em localhost para teste.");
  }
  if (url.pathname !== "/live") throw new Error("O executor deve iniciar em /live.");
  return url;
}

function opcoesJanela(diretorio, playerId = randomUUID()) {
  return {
    title: "Locufy — Executor da rádio", width: 1280, height: 850,
    webPreferences: {
      preload: path.join(diretorio, "preload.cjs"),
      partition: "persist:radio", nodeIntegration: false, contextIsolation: true, sandbox: true,
      webSecurity: true, backgroundThrottling: false, autoplayPolicy: "no-user-gesture-required",
      additionalArguments: [`--locufy-player-id=${playerId}`],
    },
  };
}

function navegacaoPermitida(destino, painel) {
  try { return new URL(destino).origin === painel.origin; } catch { return false; }
}

module.exports = { urlDoPainel, opcoesJanela, navegacaoPermitida };
