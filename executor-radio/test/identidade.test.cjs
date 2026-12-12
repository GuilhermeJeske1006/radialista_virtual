const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { identidadePersistente } = require("../identidade.cjs");

test("perfil mantém identidade após reinício; outro perfil recebe identidade própria", () => {
  const temporario = fs.mkdtempSync(path.join(os.tmpdir(), "locufy-identidade-"));
  try {
    const primeiro = identidadePersistente(path.join(temporario, "radio-a"));
    assert.equal(identidadePersistente(path.join(temporario, "radio-a")), primeiro);
    assert.notEqual(identidadePersistente(path.join(temporario, "radio-b")), primeiro);
  } finally { fs.rmSync(temporario, { recursive: true, force: true }); }
});
