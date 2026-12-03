#!/usr/bin/env node
import { serveStdio } from '@modelcontextprotocol/server/stdio';
import { connectPython } from './adapter.js';

export function selectPython(explicit: string | undefined, platform: string): string {
  return explicit || (platform === 'win32' ? 'python' : 'python3');
}

export async function main(): Promise<void> {
  const executable = selectPython(process.env.LITERATURE_EVIDENCE_PYTHON, process.platform);
  const { server, python } = await connectPython(executable);
  const handle = serveStdio(() => server);
  let shuttingDown = false;
  const shutdown = () => {
    if (shuttingDown) return;
    shuttingDown = true;
    void (async () => {
      try {
        await handle.close();
      } finally {
        await python.close();
      }
    })().catch((error: unknown) => {
      process.stderr.write(`Literature Evidence MCP shutdown failed: ${String(error)}\n`);
      process.exitCode = 1;
    }).finally(() => {
      process.stdin.off('end', shutdown);
      process.off('SIGINT', shutdown);
      process.off('SIGTERM', shutdown);
    });
  };
  process.on('SIGINT', shutdown);
  process.on('SIGTERM', shutdown);
  process.stdin.on('end', shutdown);
  // Keep buffered messages for MCP transport; EOF may already have arrived.
  if (process.stdin.readableEnded) shutdown();
}

if (import.meta.main) {
  main().catch((error: unknown) => {
    process.stderr.write(`Literature Evidence MCP startup failed: ${String(error)}\n`);
    process.exitCode = 1;
  });
}
