# Literature Evidence MCP — TypeScript adapter

This is the **npm / Node.js MCP stdio adapter** for the Python scientific literature and evidence-traceability engine in [`Furox-Art/literature-evidence-mcp`](https://github.com/Furox-Art/literature-evidence-mcp).

It does **not** reimplement scientific evaluations or make correctness claims. All 35 Python tools are discovered and forwarded dynamically, retaining their JSON schemas, error states, evidence provenance, and results.

## Install and run

**Python 3.11+ and Node.js 22+ are both required.** The Python core is published on PyPI; the npm adapter uses the unscoped name `literature-evidence-mcp`:

```sh
python -m pip install literature-evidence-mcp
npm install -g literature-evidence-mcp
literature-evidence-mcp-ts
```

From a repository checkout, install the adapter locally instead:

```sh
npm install -g ./packages/npm
literature-evidence-mcp-ts
```

If the Python executable is not available as `python3` (Unix) or `python` (Windows), set `LITERATURE_EVIDENCE_PYTHON` to its absolute path. To test unreleased Python changes, install the core from this checkout or from the GitHub source:

```sh
python -m pip install 'git+https://github.com/Furox-Art/literature-evidence-mcp.git'
```

Example MCP host configuration:

```json
{
  "mcpServers": {
    "literature-evidence": {
      "command": "literature-evidence-mcp-ts",
      "env": {
        "LITERATURE_EVIDENCE_PYTHON": "/absolute/path/to/python"
      }
    }
  }
}
```

The TypeScript adapter always runs the Python backend over local **stdio**. It does not expose unauthenticated HTTP endpoints or download executables. An inherited `MCP_TRANSPORT` value is overridden to `stdio` for the Python child. The npm adapter is not a substitute for installing Python core dependencies.

**Source fix (in 0.5.4):** host stdin EOF (including during startup), SIGINT and SIGTERM share an idempotent shutdown that closes the Python child even if closing the stdio handle fails. Startup leaves buffered stdin messages for the MCP transport to consume.

## Development

```sh
npm ci
npm run build
npm test
```

GitHub CI runs real Node-to-Python MCP protocol tests plus 100% Python statement and branch coverage. The TypeScript adapter is separately checked for 100% V8 line, branch, and function coverage. Do not treat line coverage as proof of scientific validity or correct bibliography.

License: Apache-2.0.
