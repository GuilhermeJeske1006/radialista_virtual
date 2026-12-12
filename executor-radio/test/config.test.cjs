const { test } = require("node:test");
const assert = require("node:assert/strict");
const { urlDoPainel, navegacaoPermitida, opcoesJanela } = require("../config.cjs");

test("aceita produção e localhost, rejeita credenciais, protocolos e caminhos impróprios", () => {
  assert.equal(urlDoPainel([]).href, "https://app.locufybr.com/live");
  assert.equal(urlDoPainel(["--url=http://localhost:3000/live"]).port, "3000");
  for (const url of ["http://radio.test/live", "file:///live", "https://user:senha@radio.test/live", "https://radio.test/login"]) {
    assert.throws(() => urlDoPainel([`--url=${url}`]));
  }
});

test("isola página remota e só permite navegação na origem configurada", () => {
  const painel = urlDoPainel([]);
  assert.equal(navegacaoPermitida("https://app.locufybr.com/login", painel), true);
  for (const destino of ["https://app.locufybr.com.evil.test/live", "javascript:alert(1)", "file:///tmp/test", "http://app.locufybr.com/live"]) {
    assert.equal(navegacaoPermitida(destino, painel), false);
  }
  const { webPreferences } = opcoesJanela(__dirname);
  assert.equal(webPreferences.nodeIntegration, false);
  assert.equal(webPreferences.sandbox, true);
  assert.equal(webPreferences.contextIsolation, true);
  assert.equal(webPreferences.backgroundThrottling, false);
});
