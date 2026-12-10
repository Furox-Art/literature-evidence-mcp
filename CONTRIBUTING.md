# Contributing

Submit issues with reproducible inputs, expected and observed behavior, evidence source and exact provider response (after redaction). All changes require unit tests. No API keys, confidential papers or credentials may be committed. Scientific verdict logic requires an evaluation protocol, expert review and explicit false-positive reporting. We favor conservative unknown states over confident unsupported answers.

CI gates a pull request must pass (see `.github/workflows/`): full pytest with 100% statement/branch coverage and zero skipped tests (`ci.yml`), `ruff check .` and strict `mypy`, Rust tests with 100% line coverage, Go tests with the race detector at 100% statement coverage (including the real CLI), the C++ extension build with 100% coverage, the determinism matrix, CodeQL analysis, fuzz jobs, the docs build, and the external-gold diff where applicable.

Tests must preserve UNKNOWN/NOT_VERIFIED statuses for unsupported scientific conclusions.
