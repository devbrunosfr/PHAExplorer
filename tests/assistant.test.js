import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const projectRoot = resolve(fileURLToPath(new URL('..', import.meta.url)));
const source = readFileSync(resolve(projectRoot, 'js/assistant.js'), 'utf8');

test('histórico enviado ao assistente não duplica a pergunta atual', () => {
  assert.match(source, /history:\s*history\.slice\(-6\)/);
  assert.doesNotMatch(source, /\[\.\.\.history,\s*\{\s*role:\s*'user'/);
});

test('tela de login e cadastro do assistente permanecem as mesmas', () => {
  assert.match(source, /assistant-login-form/);
  assert.match(source, /assistant-register-form/);
  assert.match(source, /AUTH_SESSION_KEY/);
  assert.match(source, /hashPassword/);
});
