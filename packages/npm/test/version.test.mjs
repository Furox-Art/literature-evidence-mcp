import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { ADAPTER_VERSION } from '../dist/adapter.js';

test('advertised MCP identity version tracks the published package version', async () => {
  const manifest = JSON.parse(
    await readFile(new URL('../package.json', import.meta.url), 'utf8'),
  );
  assert.equal(typeof manifest.version, 'string');
  assert.equal(ADAPTER_VERSION, manifest.version);
});
