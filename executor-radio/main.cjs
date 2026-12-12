const { app, BrowserWindow, Menu, Tray, nativeImage, powerSaveBlocker, dialog } = require("electron");
const { urlDoPainel, opcoesJanela, navegacaoPermitida } = require("./config.cjs");
const { identidadePersistente } = require("./identidade.cjs");

app.setName("Locufy Executor");
let painel;
try { painel = urlDoPainel(process.argv); } catch (erro) {
  console.error(erro.message);
  app.exit(1);
}
let janela, bandeja, saindo = false, recuperacao = null, falhas = 0, cargaFalhou = false;
const unico = app.requestSingleInstanceLock();
if (!unico) app.quit();
else {
  app.on("second-instance", mostrar);
  app.on("activate", mostrar);
  app.on("before-quit", () => { saindo = true; clearTimeout(recuperacao); });
  app.on("window-all-closed", () => { if (saindo) app.quit(); });
  app.whenReady().then(iniciar);
}

function mostrar() {
  if (janela && !janela.isDestroyed()) { janela.show(); janela.focus(); }
}

function recuperar(motivo) {
  if (saindo || recuperacao) return;
  falhas += 1;
  const espera = Math.min(60_000, 2000 * 2 ** Math.min(falhas - 1, 5));
  console.error(`executor_recuperando motivo=${motivo} tentativa=${falhas} espera_ms=${espera}`);
  recuperacao = setTimeout(() => {
    recuperacao = null;
    if (!saindo && !janela.isDestroyed()) void janela.loadURL(painel.href).catch(() => {});
  }, espera);
}

async function iniciar() {
  janela = new BrowserWindow(opcoesJanela(__dirname, identidadePersistente(app.getPath("userData"))));
  janela.on("close", evento => {
    if (!saindo) { evento.preventDefault(); janela.hide(); }
  });
  janela.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  const limitar = (evento, destino) => {
    if (!navegacaoPermitida(destino, painel)) evento.preventDefault();
  };
  janela.webContents.on("will-navigate", limitar);
  janela.webContents.on("will-redirect", limitar);
  janela.webContents.on("will-attach-webview", evento => evento.preventDefault());
  janela.webContents.session.setPermissionRequestHandler((_contents, _permission, responder) => responder(false));
  janela.webContents.session.setPermissionCheckHandler(() => false);
  janela.webContents.on("render-process-gone", (_evento, dados) => recuperar(dados.reason));
  janela.webContents.on("did-start-loading", () => { cargaFalhou = false; });
  janela.webContents.on("did-fail-load", (_evento, codigo, _descricao, _url, principal) => {
    if (principal && codigo !== -3) { cargaFalhou = true; recuperar(`carga_${codigo}`); }
  });
  janela.webContents.on("did-finish-load", () => {
    if (cargaFalhou) return;
    clearTimeout(recuperacao); recuperacao = null;
    console.info("executor_pagina_carregada");
  });
  // Impede repouso automático enquanto o executor opera; desligamento e suspensão forçada continuam interrompendo áudio.
  const bloqueio = powerSaveBlocker.start("prevent-app-suspension");
  app.on("will-quit", () => powerSaveBlocker.stop(bloqueio));
  const menu = Menu.buildFromTemplate([
    { label: "Mostrar transmissão", click: mostrar },
    { label: "Saída de áudio", click: () => dialog.showMessageBox(janela, {
      type: "info", title: "Saída de áudio da rádio",
      message: "Use o mixer de áudio do sistema para enviar Locufy Executor ao dispositivo ou cabo virtual capturado pelo software de transmissão.",
      detail: "Fechar esta janela mantém o áudio. Encerrar o executor interrompe a transmissão.",
    }) },
    { type: "separator" },
    { label: "Encerrar transmissão e executor", click: async () => {
      const { response } = await dialog.showMessageBox(janela, { type: "warning",
        message: "Encerrar o executor interrompe o áudio da rádio.",
        buttons: ["Continuar transmitindo", "Encerrar"], defaultId: 0, cancelId: 0 });
      if (response === 1) app.quit();
    } },
  ]);
  Menu.setApplicationMenu(menu);
  const pixels = Buffer.alloc(22 * 22 * 4);
  for (let y = 2; y < 20; y++) for (let x = 2; x < 20; x++) {
    const branco = (x >= 7 && x <= 10 && y >= 6 && y <= 16) || (x >= 7 && x <= 15 && y >= 13 && y <= 16);
    const i = (y * 22 + x) * 4;
    pixels[i] = branco ? 255 : 12; pixels[i + 1] = branco ? 255 : 88;
    pixels[i + 2] = branco ? 255 : 234; pixels[i + 3] = 255;
  }
  const icone = nativeImage.createFromBitmap(pixels, { width: 22, height: 22 });
  bandeja = new Tray(icone);
  bandeja.setToolTip("Locufy — Executor da rádio");
  bandeja.setContextMenu(menu);
  bandeja.on("double-click", mostrar);
  void janela.loadURL(painel.href).catch(() => {});
}
