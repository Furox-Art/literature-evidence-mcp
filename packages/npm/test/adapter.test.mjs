import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Client } from '@modelcontextprotocol/client';
import { InMemoryTransport, McpServer } from '@modelcontextprotocol/server';
import { connectPython, listAllTools, registerBackendTools } from '../dist/adapter.js';
import { selectPython } from '../dist/cli.js';
import { spawn } from 'node:child_process';
import { once } from 'node:events';

for (const scenario of ['ready', 'ended before main', 'ended during connect', 'handle close failure', 'Python close failure']) {
  test(`CLI shutdown lifecycle: ${scenario}`, { timeout: 10000 }, async () => {
    // Module mocks run in an isolated process: no production injection hooks or shared stdin.
    const script = `
      import assert from 'node:assert/strict';
      import { mock } from 'node:test';
      import { PassThrough } from 'node:stream';
      import { once } from 'node:events';
      import { setImmediate } from 'node:timers/promises';
      import { Client } from '@modelcontextprotocol/client';
      import { McpServer } from '@modelcontextprotocol/server';
      const scenario = ${JSON.stringify(scenario)};
      const input = new PassThrough();
      mock.getter(process, 'stdin', () => input);
      const connected = Promise.withResolvers();
      const closing = Promise.withResolvers();
      let handleCloses = 0, pythonCloses = 0;
      const messages = [];
      const onData = chunk => messages.push(chunk.toString());
      const listeners = ['SIGINT', 'SIGTERM'].map(signal => process.listeners(signal));
      mock.method(Client.prototype, 'connect', () => connected.promise);
      mock.method(Client.prototype, 'listTools', async () => ({ tools: [] }));
      mock.method(Client.prototype, 'close', async () => {
        pythonCloses++;
        if (scenario === 'Python close failure') throw new Error('Python close failed');
      });
      mock.module('@modelcontextprotocol/server/stdio', {
        namedExports: { serveStdio: factory => {
          assert(factory() instanceof McpServer);
          input.on('data', onData);
          return { close: async () => {
            handleCloses++;
            await closing.promise;
            input.off('data', onData);
            if (scenario === 'handle close failure') throw new Error('handle close failed');
          }};
        }},
      });
      const { main } = await import(${JSON.stringify(new URL('../dist/cli.js', import.meta.url).href)});
      async function endBeforeTransport() {
        const ended = once(input, 'end');
        input.end();
        // Simulates stdin already consumed by an embedder, NOT CLI behavior.
        input.resume();
        await ended;
        assert.equal(input.readableEnded, true);
      }
      if (scenario === 'ended before main') await endBeforeTransport();
      const running = main();
      if (scenario === 'ended during connect') await endBeforeTransport();
      if (!input.readableEnded) {
        input.write('buffered MCP initialize\\n');
        assert.equal(input.readableFlowing, null);
        assert.equal(input.listenerCount('data'), 0);
      }
      connected.resolve();
      await running;
      if (!input.readableEnded) {
        const ended = once(input, 'end');
        input.end();
        await ended;
        assert.deepEqual(messages, ['buffered MCP initialize\\n']);
      }
      input.emit('end');
      process.emit('SIGINT');
      process.emit('SIGTERM');
      assert.equal(handleCloses, 1);
      assert.equal(pythonCloses, 0);
      closing.resolve();
      await setImmediate();
      assert.equal(pythonCloses, 1);
      assert.equal(input.listenerCount('end'), 0);
      assert.deepEqual(['SIGINT', 'SIGTERM'].map(signal => process.listeners(signal)), listeners);
      assert.equal(process.exitCode, scenario.endsWith('failure') ? 1 : undefined);
      process.exitCode = 0;
    `;
    const child = spawn(process.execPath, [
      '--experimental-test-module-mocks', '--input-type=module', '--eval', script,
    ], { stdio: ['ignore', 'pipe', 'pipe'] });
    const stderr = [];
    child.stderr.on('data', chunk => stderr.push(chunk.toString()));
    const [code, signal] = await once(child, 'close');
    assert.equal(code, 0, stderr.join(''));
    assert.equal(signal, null);
    if (scenario.endsWith('failure')) {
      assert.equal(stderr.join('').match(/Literature Evidence MCP shutdown failed:/g)?.length, 1);
      assert.match(stderr.join(''), new RegExp(`${scenario.split(' ')[0]} close failed`));
    } else {
      assert.doesNotMatch(stderr.join(''), /shutdown failed/);
    }
  });
}

const schema = { type: 'object', properties: { value: { type: 'number' } }, required: ['value'], additionalProperties: false };

test('retains pagination and discovers each tool page', async () => {
  const seen = [];
  const tools = await listAllTools(async cursor => {
    seen.push(cursor);
    return cursor ? { tools: [{ name: 'b', inputSchema: schema }] } : {
      tools: [{ name: 'a', inputSchema: schema }], nextCursor: 'page:2',
    };
  });
  assert.deepEqual(seen, [undefined, 'page:2']);
  assert.deepEqual(tools.map(t => t.name), ['a', 'b']);
});

test('retains full MCP schema and backend success/error responses', async () => {
  const server = new McpServer({ name: 'adapter-test', version: '0.1.0' });
  const forwarded = [];
  registerBackendTools(server, [
    { name: 'echo_success', description: 'Test tool', title: 'Echo', inputSchema: schema },
    { name: 'echo_error', description: 'A failure', inputSchema: schema },
  ], async (name, args) => {
    forwarded.push({name, args});
    return {content: [{ type: 'text', text: JSON.stringify(args) }], isError: name === 'echo_error'};
  });
  const [a,b] = InMemoryTransport.createLinkedPair();
  const client = new Client({ name: 'test-host', version: '1.0.0' });
  try {
    await Promise.all([server.connect(a), client.connect(b)]);
    const result = await client.listTools();
    assert.equal(result.tools.find(t => t.name === 'echo_success').description, 'Test tool');
    assert.equal(result.tools.find(t => t.name === 'echo_success').inputSchema.required[0], 'value');
    const success = await client.callTool({name: 'echo_success', arguments: {value: 5}});
    const failure = await client.callTool({name: 'echo_error', arguments: {value: 2}});
    assert.equal(success.isError ?? false, false);
    assert.equal(failure.isError, true);
    assert.deepEqual(forwarded, [
      {name:'echo_success',args:{value:5}},
      {name:'echo_error',args:{value:2}},
    ]);
  } finally {
    await client.close();
    await server.close();
  }
});

test('unavailable backend fails rather than returning empty results', async () => {
  await assert.rejects(connectPython('/does-not-exist-literature-python'));
});

test('Python executable selection supports Windows, Unix and explicit override', () => {
  assert.equal(selectPython(undefined, 'win32'), 'python');
  assert.equal(selectPython(undefined, 'linux'), 'python3');
  assert.equal(selectPython('/path/to/python', 'win32'), '/path/to/python');
});
