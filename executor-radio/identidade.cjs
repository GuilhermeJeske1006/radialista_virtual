const fs = require("node:fs");
const path = require("node:path");
const { randomUUID } = require("node:crypto");

function identidadePersistente(diretorio) {
  const arquivo = path.join(diretorio, "player-id");
  fs.mkdirSync(diretorio, { recursive: true });
  try {
    const id = fs.readFileSync(arquivo, "utf8").trim();
    if (/^[0-9a-f-]{36}$/i.test(id)) return id;
  } catch (erro) { if (erro.code !== "ENOENT") throw erro; }
  const id = randomUUID();
  fs.writeFileSync(arquivo, id, { mode: 0o600 });
  return id;
}

module.exports = { identidadePersistente };
