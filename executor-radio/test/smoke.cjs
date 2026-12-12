// Integração real com Electron: origem local e perfil descartável, sem autenticação ou geração paga.
const assert = require("node:assert/strict");
const http = require("node:http");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { once } = require("node:events");
const { app, BrowserWindow, powerSaveBlocker } = require("electron");
const perfil = fs.mkdtempSync(path.join(os.tmpdir(), "locufy-executor-smoke-"));
app.setPath("userData", perfil);
let cargas = 0;
let redeIndisponivel = false;
const server = http.createServer((req, res) => {
  cargas += 1;
  if (redeIndisponivel) { req.socket.destroy(); return; }
  res.setHeader("Content-Type", "text/html");
  res.end(`<html><body>Teste local do executor<script>
    window.audio = new AudioContext();
    const oscillator = audio.createOscillator();
    const gain = audio.createGain(); gain.gain.value = 0;
    oscillator.connect(gain).connect(audio.destination); oscillator.start(); audio.resume();
  </script></body></html>`);
});
const esperar = ms => new Promise(resolve => setTimeout(resolve, ms));
const limite = setTimeout(() => { console.error("smoke_timeout"); app.exit(1); }, 20_000);

async function testar() {
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  process.argv.push(`--url=http://127.0.0.1:${server.address().port}/live`);
  require("../main.cjs");
  await app.whenReady();
  const janela = BrowserWindow.getAllWindows()[0];
  if (janela.webContents.isLoading()) await once(janela.webContents, "did-finish-load");
  const antes = await janela.webContents.executeJavaScript("({ tempo: audio.currentTime, estado: audio.state, executor: window.locufyExecutor.versao, playerId: window.locufyExecutor.playerId, node: typeof require })");
  assert.equal(antes.executor, "0.1.0");
  assert.equal(antes.node, "undefined");
  assert.equal(antes.estado, "running");
  janela.close();
  await esperar(1100);
  assert.equal(janela.isDestroyed(), false);
  assert.equal(janela.isVisible(), false);
  const depois = await janela.webContents.executeJavaScript("({ tempo: audio.currentTime, estado: audio.state })");
  assert.equal(depois.estado, "running");
  assert.ok(depois.tempo > antes.tempo + 0.5, "Áudio deve avançar com a janela fechada");
  assert.equal(janela.webContents.isAudioMuted(), false);
  assert.ok(powerSaveBlocker.isStarted(0));
  const recarregada = once(janela.webContents, "did-finish-load");
  janela.webContents.forcefullyCrashRenderer();
  await recarregada;
  assert.ok(cargas >= 2, "Executor deve recarregar após falha real do renderer");
  assert.equal(await janela.webContents.executeJavaScript("window.locufyExecutor.playerId"), antes.playerId);
  redeIndisponivel = true;
  const falhouCarga = once(janela.webContents, "did-fail-load");
  janela.webContents.reload();
  await falhouCarga;
  redeIndisponivel = false;
  // O Chromium também termina de carregar a página de erro. Ela não pode cancelar a recuperação.
  await esperar(5500);
  assert.equal(await janela.webContents.executeJavaScript("audio.state"), "running");
  assert.equal(await janela.webContents.executeJavaScript("window.locufyExecutor.playerId"), antes.playerId);
  console.info("smoke_ok: janela oculta, áudio avançando, isolamento, identidade estável, bloqueio de repouso e recuperação de crash/rede");
}

testar().then(() => {
  clearTimeout(limite); server.close(); app.quit();
}).catch(erro => {
  console.error(erro); clearTimeout(limite); server.close(); app.exit(1);
});
app.on("quit", () => { fs.rmSync(perfil, { recursive: true, force: true }); });
