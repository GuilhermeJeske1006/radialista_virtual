const { spawn } = require("node:child_process");
const env = { ...process.env };
// Terminais embutidos em outros aplicativos Electron podem herdar esta variável.
delete env.ELECTRON_RUN_AS_NODE;
const child = spawn(require("electron"), process.argv.slice(2), { env, stdio: "inherit" });
child.on("error", erro => { console.error(erro.message); process.exitCode = 1; });
child.on("exit", (codigo, sinal) => { process.exitCode = sinal ? 1 : codigo ?? 1; });
for (const sinal of ["SIGINT", "SIGTERM"]) process.on(sinal, () => child.kill(sinal));
