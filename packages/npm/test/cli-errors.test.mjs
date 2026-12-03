import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { resolve } from 'node:path';
import { once } from 'node:events';
import { Client } from '@modelcontextprotocol/client';
import { StdioServerTransport } from '@modelcontextprotocol/server/stdio';

function bounded(promise, label, timeout = 10000) {
  let timer;
  return Promise.race([
    promise,
    new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(label)), timeout); }),
  ]).finally(() => clearTimeout(timer));
}

// Observe the real backend's spawn/exit without replacing it or changing its stdin.
const observeBackend = `
  import cp from 'node:child_process';
  const spawn = cp.spawn;
  cp.spawn = (...args) => {
    const child = spawn(...args);
    child.once('spawn', () => process.send({ type: 'python-spawn', pid: child.pid }));
    child.once('exit', (code, signal) => process.send({ type: 'python-exit', code, signal }));
    return child;
  };
`;

for (const stop of ['EOF after tools/list', 'EOF during startup', 'immediate EOF', 'SIGINT', 'SIGTERM']) {
  test(`CLI and real Python child exit on ${stop}`, { timeout: 20000 }, async t => {
    const child = spawn(process.execPath, [
      '--import', `data:text/javascript,${encodeURIComponent(observeBackend)}`, resolve('dist/cli.js'),
    ], { env: process.env, stdio: ['pipe', 'pipe', 'pipe', 'ipc'] });
    const closed = once(child, 'close');
    const spawned = Promise.withResolvers();
    const backendExit = Promise.withResolvers();
    let backendPid;
    const stderr = [];
    child.stderr.on('data', chunk => stderr.push(chunk.toString()));
    child.on('message', message => {
      if (message.type === 'python-spawn') {
        backendPid = message.pid;
        spawned.resolve();
      }
      if (message.type === 'python-exit') backendExit.resolve(message);
    });
    const client = new Client({ name: 'cli-lifetime-test', version: '1.0.0' });
    // A stream transport lets the test end ONLY stdin, unlike StdioClientTransport.close(),
    // which can send fallback cleanup signals and hide this regression.
    const transport = new StdioServerTransport(child.stdout, child.stdin);
    t.after(async () => {
      // Failure cleanup is deliberately after all exit assertions, never a success mechanism.
      if (child.exitCode === null && child.signalCode === null) {
        if (backendPid) {
          try { process.kill(backendPid, 'SIGKILL'); } catch (error) {
            if (error.code !== 'ESRCH') throw error;
          }
        }
        child.kill('SIGKILL');
      }
      await bounded(closed, 'failure cleanup did not exit');
      await client.close();
    });
    if (stop === 'immediate EOF') {
      child.stdin.end();
    } else if (stop === 'EOF during startup') {
      await bounded(spawned.promise, 'Python did not spawn');
      child.stdin.end();
    } else {
      await bounded(client.connect(transport), 'MCP initialize did not complete');
      const { tools } = await bounded(client.listTools(), 'MCP tools/list did not complete');
      assert.equal(tools.length, 35);
      if (stop === 'EOF after tools/list') child.stdin.end();
      else child.kill(stop);
    }
    const [backend, [code, signal]] = await bounded(
      Promise.all([backendExit.promise, closed]), `${stop}: bridge or Python leaked after stdin/signal shutdown`,
    );
    assert.equal(code, 0, stderr.join(''));
    assert.equal(signal, null);
    assert.deepEqual(backend, { type: 'python-exit', code: 0, signal: null });
    assert.throws(() => process.kill(backendPid, 0), { code: 'ESRCH' });
    assert.doesNotMatch(stderr.join(''), /UnhandledPromiseRejection|startup failed|shutdown failed/);
  });
}

test('CLI fails clearly when Python cannot launch, never synthesizes evidence', async () => {
  const child = spawn(process.execPath, [resolve('dist/cli.js')], {
    env: {...process.env, LITERATURE_EVIDENCE_PYTHON: '/missing-python-command-literature-mcp'},
    stdio: ['ignore','pipe','pipe'],
  });
  const stderr = [];
  child.stderr.on('data', chunk => stderr.push(chunk.toString()));
  const [exitCode] = await once(child,'exit');
  assert.notEqual(exitCode, 0);
  assert.match(stderr.join(''), /Literature Evidence MCP startup failed:/);
});
