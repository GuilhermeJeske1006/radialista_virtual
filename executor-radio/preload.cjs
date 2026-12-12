const { contextBridge } = require("electron");
// Somente identificação; a página remota não recebe Node, IPC ou acesso ao computador.
const playerId = process.argv.find(a => a.startsWith("--locufy-player-id="))?.split("=")[1];
contextBridge.exposeInMainWorld("locufyExecutor", Object.freeze({ versao: "0.1.0", playerId }));
