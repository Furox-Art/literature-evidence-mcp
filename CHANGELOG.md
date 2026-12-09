# Changelog

Release notes for literature-evidence-mcp. Versions before 0.5.1 were not
tracked in this file.

## 0.5.4 - 2026-12-05

### Changed

- Full-text table extraction separates `th`/`td` cells and no longer repeats
  a paragraph nested inside a cell in the joined cell text, so
  `paragraph_count` and `verify_source_quote` describe one passage.
- TypeScript adapter: idempotent shutdown on host stdin EOF (including
  during startup), SIGINT and SIGTERM, and a manifest-tracked
  `ADAPTER_VERSION` instead of a stale hardcoded version string.

## 0.5.3 - 2026-12-03

### Changed

- Version-only release: the engine and adapter code are unchanged from 0.5.2.
  The bump lets the stable v0.5.3 GitHub Release run `npm-publish.yml`, which
  publishes the TypeScript adapter that npm still served as 0.5.1 (0.5.2 was
  released before that workflow existed).

## 0.5.2 - 2026-12-01

### Fixed

- `check_retraction` recognizes the Crossref update types `partial_retraction`
  and `removal` alongside `retraction`, `withdrawal` and `removed`, in both
  relation directions; a partially retracted or removed work no longer reports
  as a generic update.
- `EvidenceLedger.append` no longer re-hashes the whole chain on every write
  (O(n²) over a session). The append gate verifies only the newest link — the
  tail entry, its predecessor and the bond between them — under the same lock,
  and still refuses corrupt ledgers. `verify()` remains the full-chain audit.
- `verify_source_quote` / `source_quote` scan abstracts, table cells and figure
  captions in addition to body paragraphs, without double counting, and accept
  `max_chars` so the 30k retrieval truncation is configurable instead of fixed.
- `check_retraction` now reads both Crossref relation directions. A retracted
  article carries `updated-by`; a retraction notice carries `update-to`.
  Reading only `update-to` reported "no update" for the retracted article
  itself. Responses now include `updated_by` alongside `updates`, and the new
  `RETRACTION_NOTICE_REPORTED` status distinguishes a queried notice from a
  retracted work.
- `crossref_update_alerts` consumed the same wrong relation direction and now
  propagates only `updated-by` notices, with all DOIs fetched concurrently
  instead of one at a time.
- `verify_quote` and `source_quote` reject trimmed quotes shorter than three
  characters; single-character matches are not meaningful evidence.
- `EvidenceLedger.verify()` now reads under the same `FileLock` as appends, so
  a concurrent append cannot surface as a false tamper verdict. Appends reuse
  the already-held lock instead of acquiring it twice.

### Security

- CI lints every tracked Python file instead of a hand-maintained list and
  type-checks the package with mypy; ruff and mypy are pinned in the dev extra.
- Add Dependabot, OpenSSF Scorecard, dependency review and `CITATION.cff`.

### Determinism

- The determinism workload now samples the compiled C++ meta-analysis binding
  (`fixed_effect`, `random_effects_dl` and leave-one-out) instead of only the
  pure-Python core, and the matrix job builds `native/cpp_meta` on all three
  operating systems and fails when the extension is missing or a leave-one-out
  report is dropped. C++ reports are rounded to 12 decimals before hashing, so
  cross-compiler float noise cannot trip the cross-OS gate while systematic
  drift still does.

## 0.5.1 - 2026-10-21

### Release integrity

- The 0.5.0 artifacts on PyPI were uploaded on 2026-10-19T22:42Z from the
  `4d40dae` source tree, before the `v0.5.0` tag existed. The tag-based
  checkout therefore does not describe the published 0.5.0 artifacts.
- The published 0.5.0 artifacts do not contain the `citation_traversal`
  request-budget fix from `9771e3a`: `fetch()` now refuses a thirteenth
  request through a single `_RequestBudgetExhausted` path, and the
  unreachable backward-direction budget guard was removed. A tag-based
  build of 0.5.0 would contain that code, so tag and PyPI artifact were
  not equivalent.
- 0.5.1 must be built from the tagged commit, with the tag created before
  publication, so the tag and the PyPI artifacts describe the same tree. The
  published artifacts must contain the `citation_traversal` fix; do not
  rebuild 0.5.0 from the tag and treat it as the published artifact.

### Fixed

- Enforce the twelve-request citation-traversal budget in one place and
  mark traversal output incomplete when the budget is exhausted
  (`9771e3a`).
- Apply the remaining CodeQL hardening and test changes from
  `9771e3a` and `9df3d39` that landed after the 0.5.0 upload.

### Docs

- Add the `SKILL.md` agent skill manifest with version metadata 0.5.1
  (`0e60299`).
- Correct the README adapter heading to v0.5.1 and update both adapter
  tool-count references from 20 to the 35 tools registered by the server.
