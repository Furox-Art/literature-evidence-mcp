# Literature Evidence MCP

[![npm version](https://img.shields.io/npm/v/literature-evidence-mcp.svg)](https://www.npmjs.com/package/literature-evidence-mcp)
[![PyPI](https://img.shields.io/pypi/v/literature-evidence-mcp.svg)](https://pypi.org/project/literature-evidence-mcp/)

An open-source **scientific literature and evidence provenance** MCP server.

> **Important:** v0.5.4 is a **bibliographic/traceability and evidence-audit toolset**, NOT an automated peer reviewer, meta-analysis engine, certified PRISMA-compliant review engine, validated quality score, or scientific truth oracle. It never labels a paper scientifically proven solely from an abstract or citation. The v0.5 PRISMA and PDF provenance helpers are workflow utilities, not certified complete systematic-review engines.

## Core features (complete tool table, v0.5.4)

| MCP tool | Status / guarantee |
| --- | --- |
| `search_literature` | OpenAlex, Europe PMC, Crossref concurrent metadata search, DOI deduplication, provider error reporting. Search is non-exhaustive. |
| `get_paper` | Crossref metadata, relations, publisher links. |
| `verify_citation` | Exact normalized DOI/title metadata match, NOT content verification. |
| `check_retraction` | Crossref `updated-by` and `update-to` relations, including Retraction Watch updates where available. Absence is inconclusive. |
| `read_fulltext` | Europe PMC/PMC XML for supplied PMCID; records section/paragraph-span IDs, offsets, XML and paragraph SHA-256, and truncation. No PDF page claims. |
| `verify_source_quote` | Fetches Europe PMC JATS XML and returns direct matching passage IDs (body paragraphs, abstracts, table cells and figure captions), section, and hashes; `max_chars` configures retrieval truncation; no scientific validity verdict. |
| `verify_claim` | Deterministic literal text presence only. Does not prove scientific claim. |
| `assess_methodology` | Transparent keyword/phrase screening; NOT risk-of-bias evaluation. |
| `audit_methodology` | Outcome-specific source-anchored HUMAN-SUPPLIED annotation validation. Flags untraceable/contradictory evidence; never infers formal RoB2/ROBINS-I judgments. |
| `audit_pmc_methodology` | Fetches Europe PMC full-text JATS XML by PMCID and independently anchors human annotations to exact paragraphs with source SHA-256; handles truncated sources explicitly. |
| `check_statistical_reporting` | Screens user-supplied p values, sample sizes and CI range inconsistencies; does NOT recompute analyses. |
| `compare_studies` | Metadata comparison, NOT conflicting results inference. |
| `find_data_and_code` | Publisher-registered Crossref links; cannot guarantee raw data/code. |
| `build_evidence_graph` | Validates explicit user-supplied nodes and evidence-referenced edges. No inferred evidence. |
| `log_review_search` | Timestamped multi-provider search log; NOT PRISMA screening. |
| `export_evidence` | Append local hash-chained JSONL evidence record with cross-process file locking. |
| `verify_evidence_ledger` | Integrity check detects modified rows; cannot detect wholesale replacement/truncation without an external signed anchor. |
| `search_literature_extended` | Four-source search including optional Semantic Scholar; never claims exhaustive recall. |
| `expand_citation_chain` | Bounded OpenAlex citation links, forward/backward; edges remain unverified metadata. |
| `export_bibliography` | Export supplied metadata as BibTeX/RIS/CSL-JSON; NOT scientific verification. |
| `rust_locate_quote` | Opt-in Rust PyO3 literal quote match; no interpretation of scientific meaning. |
| `go_parallel_provider_status` | Opt-in concurrent Go status probe for three fixed literature APIs. |
| `go_literature_records` | Opt-in Go metadata retrieval with local cache and a five-second request gate. |
| `cpp_fixed_effect_meta` | Opt-in C++ fixed-effect numerical pooling; heterogeneity/bias not assessed. |
| `cpp_random_effects` | DerSimonian-Laird pooling with Q, I², tau², approximate interval and leave-one-out. |
| `record_risk_of_bias` | Record two human RoB2/ROBINS-I V2 Nov-2025 appraisals; flag disagreements. |
| `record_grade` | Record human GRADE reasoning without inferring a validated certainty score. |
| `prisma_dual_screen` | Two independent reviewer screening decisions and one-stage PRISMA flow counts. |
| `prisma_review_flow` | Auditable PRISMA identification/screening and explicit missing full-text stages. |
| `pdf_page_provenance` | User-supplied PDF: page hash, quote offsets, table and image bounding boxes. |
| `propagation_alerts` | Source-linked correction/retraction alerts without treating citations as retractions. |
| `crossref_update_alerts` | Fetch Crossref publication notices and flag citation descendants for review. |
| `bm25_rank_evidence` | Opt-in BM25 ranking of caller-supplied abstracts; never certifies scientific support. |
| `nli_assess_evidence` | Offline pinned NLI support/refute/insufficient MODEL estimate; never verified truth. |
| `nli_assess_challenger_evidence` | Explicitly selected, locally pinned experimental NLI; never scientific proof. |

**Source fix (in 0.5.4):** full-text table extraction separates `th`/`td` cells with whitespace, independent of XML formatting, while keeping inline text within each cell together. A paragraph nested inside a table cell is emitted once, as its own span, and is no longer repeated inside the joined cell text, so `paragraph_count` and `verify_source_quote` matches describe one source passage rather than two. Quote matches remain textual only; offsets and hashes describe the extracted text, not scientific validity.

## Install and run

Requires Python 3.11 or later.

```sh
python -m pip install literature-evidence-mcp
literature-evidence-mcp           # stdio; no terminal output is expected
```

To work on the source instead:

```sh
python -m venv .venv
. .venv/bin/activate                     # Linux/macOS
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -e '.[dev,retrieval]'
pytest -q
literature-evidence-mcp           # stdio; no terminal output is expected
```

Local HTTP (do not expose to the Internet without an authenticated proxy):

```sh
MCP_TRANSPORT=streamable-http MCP_PORT=8000 literature-evidence-mcp
# MCP endpoint: http://127.0.0.1:8000/mcp
```

PowerShell:

```powershell
$env:MCP_TRANSPORT = "streamable-http"; $env:MCP_PORT = "8000"; literature-evidence-mcp
```

Configure your MCP client to execute `literature-evidence-mcp` as a local subprocess. SDK: [MCP Python v2](https://py.sdk.modelcontextprotocol.io/).

OpenAlex basic queries can be keyless but have a restrictive daily budget. Obtain a key from OpenAlex and set `OPENALEX_API_KEY` for regular use. Optional configuration also includes `SEMANTIC_SCHOLAR_API_KEY`, `EVIDENCE_LEDGER_PATH`, `LITERATURE_EVIDENCE_CACHE_DIR`, `LITERATURE_EVIDENCE_GO_BIN`, `LITERATURE_EVIDENCE_NLI_MODEL_DIR`/`_DEVICE`, and `MCP_TRANSPORT`/`MCP_PORT` — see [`.env.example`](.env.example) for the full annotated list. Environment variables are not committed.

## Scientific integrity and constraints

- **Exact / proxy / unknown:** tools distinguish bibliographic facts, text matches, and method-term proxies from scientific validation. All uncertain scientific conclusions remain `NOT_VERIFIED` / `SCREENING_ONLY`.
- Never interpret zero search results as evidence a paper does not exist. Providers may be unavailable, rate-limited, incomplete or stale.
- Crossref retraction check is a **metadata check**, not a global clearance certificate.
- No unrestricted URL retrieval: fixed trusted origins and API paths, DOI and PMCID validation, request timeouts, streaming response-size limits, bounded retries.
- Raw bibliographic responses are not persisted unless explicitly passed into `export_evidence` or through `log_review_search`. The one exception is the opt-in Go records cache (`LITERATURE_EVIDENCE_CACHE_DIR`), which stores provider payloads under a TTL for rate-limit efficiency; cache hits are marked `LOCAL_UNVERIFIED_CACHE` and are never evidence by themselves.
- Full-text reuse and redistribution are controlled by source/publisher licenses; this server does not download arbitrary PDFs or bypass access controls.
- Hash-chain is not independently authenticated; keep external checkpoints if you need tamper-evidence against complete log replacement. v0.3 and later serialize writers across processes using a local lock file; they cannot guarantee atomic behavior on all network filesystems.

## Current limitations and roadmap (NOT YET IMPLEMENTED)

1. Evaluate API coverage/precision against independently labeled benchmark queries and monitor API drift.
2. Licensed PDF retrieval/redistribution and verified figure/table contents; v0.5 adds bounded caller-supplied PDF page text, table and image object provenance but does not fetch or redistribute PDFs.
3. Human-supervised formal RoB 2, ROBINS-I, GRADE; v0.3 adds cited annotation traceability and numerical field screens but NOT validated risk judgments or statistical reproduction.
4. Citation graph with independently verified edge provenance; v0.5 adds caller-supplied edge traversal and Crossref notice propagation, but edges and notices remain provider-asserted.
5. Full two-stage PRISMA 2020 retrieval, study-level inclusion/adjudication and report export; v0.5 adds caller-supplied two-reviewer screening records and checklist/identification accounting.
6. Audited quantitative extraction/meta-analysis with independent statistical tests and uncertainty.
7. API rate accounting, request queueing, persistent cache, integration/security hardening and authenticated hosting.
8. Obtain a blind expert-labeled retrieval and risk-of-bias test set; current ROBoto2 excerpt-match audit and 3-query competitor smoke cannot prove accuracy superiority.

## v0.3 evidence audit and external evaluations

- 17 MCP tools (3 new: `audit_methodology`, `audit_pmc_methodology`, `check_statistical_reporting`).
- External ROBoto2 benchmark: **174 of 413** delimited expert quote excerpts were located verbatim in PDF-parsed article text across **93 studies** (**42.13%**); 0/413 rotated control matches. This is NOT bias-judgment or scientific accuracy; quoted reviewer notes and PDF parses can differ. Dataset licensing not verified; raw dataset is not redistributed. See [benchmark protocol](docs/benchmark-protocol.md) and [aggregate report](reports/roboto2-excerpt-benchmark.json).
- Same-query, same-provider retrieval smoke tests comparing this MCP, Athenaeum, and Paper Search MCP are recorded in [competitor audit](docs/competitor-audit.md) and `reports/live-*.json`. Counts and times are not expert relevance metrics, and no performance dominance is asserted.

## Testing

Offline deterministic tests mock every external provider and check concurrent ledger writers, covering DOI validation, error handling, failure isolation, ambiguous status reporting, ledger corruption, method-screening caveats and evidence graph validation.

**Verification:** On 2026-10-18, 20 baseline v0.2 tests passed with the real MCP v2 SDK in a connected development environment, including in-process MCP tool discovery/call. The opt-in `python scripts/live_smoke.py` also passed for OpenAlex, Europe PMC and Crossref. CI does not run live provider checks. Hosted Streamable HTTP, production resilience, source accuracy, formal risk-of-bias validity, and competitive superiority have NOT been independently verified.

## Executed live competitor search and prospective expert-review preparation

[19 October 2026 same-query live comparison](docs/live_doi_competitor_smoke_20261019.md)
ran the project, Athenaeum and Paper Search MCP on the same three historical
queries, capped at five hits from each of OpenAlex/Crossref/Europe PMC.
Returned counts were respectively **43/45/44** (DOI-bearing **38/41/39**).
**Counts and overlap are not relevance, retrieval precision, or verified
scientific superiority**, and an opponent can suppress provider failures.

**Scope: both scientific literature retrieval and scientific evidence
assessment across all research disciplines**, not neuroscience or biomedicine
alone. Mathematics, physics, chemistry, biology, astronomy, computer science
and other fields are eligible; their independent domain-specific expert
review and scientific criteria remain to be specified.

The [new general-science expert-blind protocol](docs/general_science_expert_blind_validation_protocol.md)
adds an operational, label-free packet writer with separate HMAC-keyed private
identity mapping and fail-closed synthetic tests. **No new human gold,
independent reviewers, adjudication or prospective blind test occurred.**
Primary scientific decisions await user authorization; no default NLI or
other scientific model was changed.

## Completed fixed-corpus NFCorpus exploratory retrieval evaluation

The [two-public-dataset exploratory report](docs/two_public_dataset_exploratory.md)
contains NFCorpus **323-query** fixed-corpus BM25 measurements, using the
pre-existing `BM25Okapi` implementation without changing default MCP behavior.
Known-positive Recall@10 was **14.49%**, first-known-positive MRR@10 was
**0.512**, and 25/323 queries had no lexical overlap. These measure different
properties, and **no external competitor was compared**. Other public tests
remain retrospective, not independent prospective validation.


The full public VitaminC evaluation used 55,197 source pairs on the existing
three pinned NLI checkpoints: original DeBERTa-small **54.69%** accuracy,
FEVER/ANLI-base **60.18%**, and general DeBERTa-base **58.20%**.
**Important negative result:** FEVER/ANLI-base REFUTE recall **41.95%** is
below the original small model's **57.88%**. All results remain exploratory;
no production/default change or statistically confirmed scientific win.

## Pinned independent-test candidates (no gold unblinding)

The [candidate source and license audit](docs/dual_track_candidate_sources.md)
records initial immutable integrity checks for **BEIR NFCorpus** biomedical
retrieval and **VitaminC** three-way Wikipedia fact-checking. The source-pin
stage verified bytes before opening test labels; **subsequent exploratory
runs did evaluate the public test labels** and are documented separately.
These public benchmarks are **not prospectively blinded**, and possible
pretraining/test leakage is unresolved. This historical biomedical and
Wikipedia evaluation does **not limit the general-science project scope**.
No independent expert-labeled head-to-head superiority is claimed.

## Two-track head-to-head scientific comparison (offline audit)

The [frozen-input two-track comparison harness](docs/dual_track_head_to_head.md)
separately examines **retrieval of known relevant papers** and **SUPPORT / REFUTE /
INSUFFICIENT evidence decisions** on identical case IDs across two or more
real system outputs. It requires pinned gold/prediction SHA-256 and retains
NULL/MIXED/BLOCKED/ERROR, missing positive labels, and negative results.
Existing historical SciFact, HealthVer, HealthFC and competitor smokes remain
exploratory: none proves independent blinding or general superiority. The
harness intentionally does **not** choose a primary metric, winner, or
significance test without an approved scientific protocol.

## Extended discovery and citation chain (35 MCP tools)

Two optional, provenance-conscious tools strengthen bibliographic exploration:
`search_literature_extended` queries **OpenAlex, Europe PMC, Crossref and
Semantic Scholar** concurrently; each source's errors and disagreements are
preserved, and missing/invalid DOI records are never silently merged by title.
`expand_citation_chain` performs **bounded 1–2 hop forward/backward OpenAlex
citation traversal** with fixed request and node caps, explicit partial states,
and source-identified, *provider-asserted* edges. Neither tool ranks or
scientifically validates research, and neither claims exhaustive search. The
original three-provider `search_literature` behavior is unchanged.
Semantic Scholar may return HTTP 429 without an optional API key; the
optional tool explicitly reports `RATE_LIMITED` and the HTTP code. Citation
traversal now fails closed on an OpenAlex seed DOI mismatch or missing DOI.
[Protocol, examples, hard limits and verification](docs/extended_search_citation_traversal.md).

## Bibliographic export (MCP tool 14 of 35)

The offline, opt-in `export_bibliography` MCP tool converts supplied citation metadata
to **BibTeX, RIS or CSL-JSON**, with injection-safe escaping, explicit DOI
syntax/verification separation, missing-field honesty and conflict flags. It
closes an earlier documented reference-export feature gap without adding a
source provider or asserting scientific accuracy. See
[reference export and reproducibility](docs/bibliography_export.md).
No Zotero sync/account integration. The Node adapter uses the unscoped npm name `literature-evidence-mcp`.

## License and contributions

Apache-2.0. See [LICENSE](LICENSE), [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md). Neither the license nor this repository grants rights to republish third-party scientific articles.

## Documentation references

- [MCP Python SDK v2](https://py.sdk.modelcontextprotocol.io/)
- [OpenAlex API](https://help.openalex.org/api/)
- [Crossref REST](https://api.crossref.org/swagger-ui/index.html)
- [Crossref + Retraction Watch](https://www.crossref.org/documentation/retrieve-metadata/retraction-watch/)
- [Europe PMC REST](https://europepmc.org/RestfulWebService)

## v0.2 technical change log

- Added direct full-text quote provenance (`verify_source_quote`), explicit section and paragraph IDs, UTF-8 text hashes and truncation indicators.
- Replaced unbounded HTTPX body buffering with a streamed 2 MB JSON / 4 MB XML response cap.
- Serialized evidence writes across independent callers/processes using `filelock` and `asyncio.to_thread`; the ledger still requires independently stored checkpoints for stronger guarantees.
- Added regression tests for nested sections, source offsets, missing quotations, oversized responses and concurrent writers.

**Scientific limits remain:** matching text is not proof, keyword methodology screening is not a formal bias assessment, and no independent competitor benchmark has been performed.
## v0.3 technical change log

- Real Europe PMC XML paragraph source-bound annotation audit, distinguishing incomplete retrieval from proven absence; never claims RoB2 assessment.
- 98 deterministic unit and protocol tests; 100% Python statement and branch coverage on local Python 3.12, including error paths. GitHub CI enforces 100% across Python 3.11, 3.12 and 3.13.

- Human-supplied outcome-specific methods evidence traceability; unknowns and contradictions explicit.
- Mechanical checks for invalid p-values, sample sizes and interval bounds; no fabricated inferential statistics.
- Pinned external ROBoto2 research benchmark with aggregate report, licensing caveat and non-comparable RoB category warning.
- Three-engine public-provider retrieval smoke and evidence-based competitor feature matrix; no claimed superiority.

## Coverage policy (strict)

The CI workflow runs the complete deterministic suite with both statement and branch coverage. The fail-under threshold is **100%** across all packaged Python code; no modules, files, functions, or error paths are excluded via coverage omit directives or pragma flags. Code changes must add executable tests covering every new line and branch before merging. Coverage is not equivalent to scientific or statistical validity. The current
suite has 377 test functions across 44 test files (parametrization expands
the collected count further).

Reproduce locally:

```sh
pytest -q --cov=literature_evidence_mcp --cov-branch --cov-report=term-missing --cov-fail-under=100
```

Requires the `[retrieval]` extra installed (see the source install above);
without it the BM25 retrieval tests fail instead of skipping.

## v0.3.1: live full-text negotiation and guarded literal citation matching

- Fixed Europe PMC `fullTextXML` HTTP content negotiation: XML requests use `Accept: application/xml` instead of the JSON default, which previously produced `406 Not Acceptable` in live calls. Live smoke on 2026-10-18 retrieved 47 XML paragraphs from `PMC7121925` and verified a sourced paragraph quote; external API availability may change.
- Aligned quoted-text checks across `verify_claim`, `verify_source_quote` and methodology audits. Case-insensitive and whitespace-flexible comparison now requires intact Unicode word boundaries where a quoted token begins or ends with a word character. The word `significant` can no longer be verified from `insignificant`, nor `effective` from `ineffective`. Punctuation in quoted snippets remains literal.
- Both direct-text and Europe PMC JATS quote lookups return start/end character offsets (direct text or local paragraph) and source hashes; absence from truncated XML is explicitly marked `NOT_VERIFIED_SOURCE_TRUNCATED`. No claim of scientific validity or inferred method quality is introduced.
- The GitHub CI gate remains **100% statement AND branch coverage** on Python 3.11, 3.12 and 3.13; no coverage exclusions.

## v0.3.2: strict work identity guards for literature search

- Search results now normalize DOI text using the same validated canonical syntax as direct DOI lookups. DOI URL prefixes and case variants are normalized before merging provider records. `SYNTAX_VALID_NOT_RESOLVED` explicitly means the DOI *shape* passed validation, **not** that the DOI or scientific claim was independently resolved.
- Untrusted provider DOI values that fail validation are preserved as `doi_raw` with `doi_status=INVALID_PROVIDER_DOI_NOT_RESOLVED`, while the normalized `doi` value is `null`. No cross-provider aggregation is performed on invalid DOI strings.
- Work records with no DOI are kept separate, even when providers report identical titles or the same provider returns repeated titles. Their `doi_status=MISSING` denotes missing evidence of work identity, not evidence that no DOI exists.
- Provider disagreements and source provenance from v0.3.1 remain visible. No metadata consistency check or DOI format validation is a scientific truth verdict.
- **Quality gate unchanged:** 100% statement and branch coverage across Python 3.11, 3.12 and 3.13, including DOI normalization and all error paths.

## Node.js / TypeScript MCP adapter (repository and npm v0.5.4)

An optional **TypeScript v2 MCP stdio front end** is available under [`packages/npm`](packages/npm). It dynamically discovers the Python server's available MCP tools (35 in v0.5.4), forwards their input schemas and result/error statuses unchanged, and keeps all scientific decisions in the Python core. It provides a Node/npm integration point without rewriting or duplicating the scientific methodology. **Both Python and Node.js are required; this is not a standalone TypeScript scientific engine.**

The adapter in this repository is version 0.5.4, and the npm registry `latest` dist-tag serves 0.5.4. The [`npm-publish.yml`](.github/workflows/npm-publish.yml) workflow runs automatically on a stable release and publishes the adapter through npm Trusted Publishing with a signed provenance attestation (the one-time trusted-publisher registration is documented in the workflow header; if it was still missing when the release fired, re-run the `npm-publish` job from the Actions tab).

PyPI is published by [`release.yml`](.github/workflows/release.yml): pushing a `v*` tag first runs the full test suite with the 100% coverage gate on the tagged commit, then uploads the tested distributions with `pypa/gh-action-pypi-publish` through PyPI Trusted Publishing — the publish job holds `id-token: write` and exchanges the workflow's OIDC identity for a short-lived upload token, so no long-lived PyPI token secret exists. `workflow_dispatch` is a recovery path for a tag ref only (for example `gh workflow run release.yml --ref v0.5.4`): the publish job refuses any run whose ref is not a tag, whose tag is not exactly `v` plus the `pyproject.toml` version, or whose commit is not an ancestor of `origin/main`.

After a successful publish, `.github/workflows/sign-release.yml` attaches a
cosign-signed source archive (`.tar.gz` plus its `.sigstore` bundle) to the
GitHub Release (skipped when no GitHub Release/tag exists or the release is
already signed). The documentation site at
<https://furox-art.github.io/literature-evidence-mcp/> is built and deployed
by `.github/workflows/docs.yml`.

Install the adapter (Python 3.11+ and Node.js 22+ are both required):

```sh
python -m pip install literature-evidence-mcp
npm install -g literature-evidence-mcp
literature-evidence-mcp-ts
```

**Source fix (in 0.5.4):** the stdio adapter closes its Python child when host stdin reaches EOF (including during startup), or on SIGINT/SIGTERM. Shutdown is idempotent and still closes Python if the stdio handle fails to close; stdin is left to the MCP transport, not drained during startup.

Or, from a checked-out repository:

```sh
python -m pip install -e .
npm install --prefix packages/npm
npm run --prefix packages/npm build
LITERATURE_EVIDENCE_PYTHON=python3 node packages/npm/dist/cli.js
```

Windows users should point `LITERATURE_EVIDENCE_PYTHON` to their installed Python executable. The npm package name is `literature-evidence-mcp`; **a successful CI run does not imply a release was published**. The Python test gate remains 100% statement/branch coverage; a separate Node.js CI job checks real client-to-Python MCP protocol behavior and **100% TypeScript line/branch/function coverage**, plus package packing. The opt-in Rust text matcher was added in v0.4 (not in the original TypeScript adapter release).

## Parallel native accelerators / numerical component (v0.4)

Three independently developed components are available in native/rust_text,
native/go_sources and native/cpp_meta. Their five explicit MCP endpoints are
rust_locate_quote, go_parallel_provider_status, go_literature_records,
cpp_fixed_effect_meta and cpp_random_effects.
They are optional: an unavailable component returns NATIVE_NOT_INSTALLED,
and the original Python scientific pipeline remains unchanged. The TypeScript
MCP bridge dynamically discovers the now 35 Python tools. Before v0.5.0 there
was no npm registry publication; stable releases publish the adapter
automatically (v0.5.3 onward, see the Node.js adapter section).

Rust matches source text, not research claims. Go probes availability of three
fixed API endpoints concurrently, not research quality. C++ computes fixed-effect
inverse-variance pooling from supplied effects and standard errors; it does not
establish study eligibility, homogeneity, bias control or causal validity.
Details: [native module instructions](docs/native-modules.md).

Quality rules: the existing Python/TypeScript CI retains 100% statement and
branch coverage. Rust enforces 100% executable-source-line coverage, Go
combines instrumented unit tests and the real CLI for 100% statements, and
C++ enforces 100% executable-source-line coverage while excluding only
noncode-only braces from GCC's mapping (explicitly reported). All native
modules have distinct integration CI jobs; no scientific superiority is claimed.


## v0.5 Review-workflow and analytical additions

35 MCP tools include new two-reviewer human RoB 2 / ROBINS-I V2 judgment
records, GRADE domain recordkeeping, two-reviewer screening, PRISMA 2020
checklist (42 reporting rows)/identification accounting, bounded supplied
PDF page text and table/image object provenance, Crossref notice propagation
without mislabeling citing papers, and C++ DerSimonian-Laird random-effects
and leave-one-out numerical calculations. Go now retrieves bounded real
metadata with a local TTL cache and five-second batch request gate.

These tools are workflow and numeric helpers: clinical methodological
accuracy, full PRISMA compliance, image/table contents and scientific truth
are NOT automatically established. See docs/review-science-coverage.md.

The CI enforces 100% Python statement/branch coverage, 100% TypeScript
line/branch/function coverage, strict Rust/Go/C++ native gates, plus
Windows and macOS native build checks. npm publication was not automated
for the v0.5 change itself; since 0.5.3 the adapter publishes automatically
on stable releases (npm `latest` currently serves 0.5.4).

## External independent labeled benchmark (SciFact + EvidenceBench)

**Scientific superiority was not demonstrated.** The new pinned, reproducible
[external gold evaluation](docs/external_gold_evaluation.md) runs SciFact's
labeled dev claims and EvidenceBench's 293-paper original test set, with
source SHA-256 hashes, training-only lexical threshold selection, documented
independent rank-bm25 and lexical baselines, paper/claim-cluster bootstrap
confidence intervals, and explicit absence of semantic claim predictions.
Original raw copyrighted/licensed papers and annotations are NOT stored in
the repository. CI recreates both published **aggregated** reports byte-for-byte.
No npm registry publication is performed by this benchmark.

## Open-corpus SciFact retrieval evaluation

A separate [full-corpus evaluation protocol](docs/scifact_full_corpus.md) measures independent BM25 and lexical retrieval across all 5,183 SciFact abstracts. The historical benchmark did **not** modify the scientific MCP; a separate opt-in local BM25 candidate ranker is now available. No unsupported science-accuracy claims are made. Aggregated results are persisted as GitHub CI artifacts and are not published to npm.

## Optional BM25 evidence candidate ranking (MCP tool 33 of 35)

`bm25_rank_evidence` uses [rank-bm25](https://pypi.org/project/rank-bm25/) to
rank **caller-supplied** paper titles and abstracts. It is not invoked by the
existing scientific methods, does not fetch publications, and cannot verify a
paper's authenticity or whether a scientific claim is supported. The
dependency is installed *only by explicit choice*:

```bash
python -m pip install -e '.[retrieval]'
```

Without that optional extra, the tool remains discoverable but returns
`OPTIONAL_BM25_NOT_INSTALLED`. No automatic installation or npm publication
takes place in this change. See [usage, input restrictions and scientific cautions](docs/bm25_evidence_ranking.md).

## Experimental offline claim/evidence NLI (MCP tool 34 of 35)

An explicitly optional, **not clinically validated** three-way
`nli_assess_evidence` MCP tool evaluates whether a caller-supplied passage
*appears to* support, refute or provide insufficient model evidence for a
claim. The DeBERTa NLI model runs offline (its safetensors weights are
SHA-256-verified against the pinned revision; config/tokenizer files load
local-only with `trust_remote_code=False`) and never
modifies the existing source-search/quote-verification or RoB/PRISMA/GRADE
workflow. Without a configured model it abstains.

**Independent SciFact DEV audit (338 gold rationale sets):** 39.1%
non-abstaining coverage, **83.3% conditional accuracy on 132 decided
examples**, and **32.5% correct over all 338** when abstentions count as not
correct. A train-majority unconditional baseline scored **63.9%**, so no
full-coverage superiority was demonstrated. The SciFact evaluation has
**no independent insufficient-evidence class** and was given gold
source rationales; neither scientific reliability nor end-to-end
retrieval performance is established.

[Full scientific protocol, reproducibility and limitations](docs/nli_scientific_validation.md).
Optional local dependency: `pip install -e '.[nli]'`. The NLI model files and
dependency are not distributed through npm.


## HealthVer three-class scientific validation (external held-out labels)

The opt-in NLI tool was evaluated **without HealthVer fine-tuning or test
threshold selection** on the 1,823 human-labeled HealthVer TEST pairs:
**46.57% three-way accuracy; macro-F1 38.42%; neutral F1 58.83%**.
SUPPORT recall was only **8.20%**. On 1,694 unique claim–evidence pairs,
accuracy dropped to **43.09%**. An always-majority baseline selected using
TRAIN scored **39.88%**, so the test does **not** establish clinically
reliable fact verification or scientific superiority. Both neutral
predictions and low-confidence abstentions count as NEUTRAL for this
limited benchmarking task; they are **not proof of insufficient evidence**.

A frozen-model error audit finds **1,447 raw NEUTRAL-argmax cases**,
including **540 gold SUPPORT and 269 gold REFUTE** errors. The uncalibrated
model also has **ECE 0.493**. These are not problems fixed by the optional
module's existing thresholds; no model or production decision rule was changed.

[Full HealthVer test methodology, class confusion and repeat-sensitivity
analysis](docs/healthver_three_way_validation.md). The raw HealthVer
data and large model weights are never published to the repository.


## Explicitly selected experimental NLI alternatives (MCP tool 35 of 35)

Two additional pinned third-party NLI checkpoints are now available
**only through an explicitly selected, local, offline
`nli_assess_challenger_evidence` challenger tool**, with model files,
tokenizer and configuration SHA-256 validated.
The current scientific model and original tools are unchanged.

Exploratory HealthVer comparison: FEVER/ANLI DeBERTa-base had **48.99%
accuracy and 41.67% macro-F1** versus original **46.57% and 38.42%**;
its SUPPORT recall remained only **14.01%**. SciFact oracle-rationale
classification also improved. Previously examined datasets are **not
sufficient to select a production winner**. Neither alternative is
clinically reliable or a scientific truth verifier.

[Two-dataset protocol, test artifacts, and opt-in usage](docs/nli_challenger_comparison.md).

A third, explicitly exploratory [HealthFC syntax-only question normalization audit](docs/healthfc_syntax_only_audit.md) uses only 511 conservatively transformed questions; 239 are excluded and meaning equivalence is **not expert-verified**. On this unreviewed subset, FEVER/ANLI accuracy was **70.25%** versus original **59.30%**; this is **not confirmatory superiority**. Original/transformed CC BY-NC-ND texts are not published.
No npm registry publication accompanies this audit.

## Related projects

Part of the Furox scientific-computing portfolio: independently versioned projects that pair agent-facing interfaces (MCP servers and Agent Skills) with deterministic, fail-closed verification.

- [scientific-computing-system](https://github.com/Furox-Art/scientific-computing-system) — zero-dependency Python numerics with run manifests.
- [scientific-computing-system-2.0](https://github.com/Furox-Art/scientific-computing-system-2.0) — NumPy/SciPy/pandas build with replayable fit records.
- [scientific-toolkit](https://github.com/Furox-Art/scientific-toolkit) — MCP gateway over nine research tools.
- [axiomize](https://github.com/Furox-Art/axiomize) — unit-checked modeling engine with SBML, CellML and Modelica export.
- [axiomize-quantum-skills-2.0](https://github.com/Furox-Art/axiomize-quantum-skills-2.0) — modeling engine plus quantum-inspired reasoning bundle.
- [quantum-reasoning-skill](https://github.com/Furox-Art/quantum-reasoning-skill) — agent skill that keeps competing hypotheses alive.
- [plan-auditor](https://github.com/Furox-Art/plan-auditor) — evidence-based completion gate for coding agents.
- [nomosguard](https://github.com/Furox-Art/evidence-ledger-policy-gate) — deterministic security decision layer with a hash-chained ledger.
- [eq-layer](https://github.com/Furox-Art/eq-layer) — interaction-policy layer that decides how an agent speaks.
- [repocraft](https://github.com/Furox-Art/deterministic-recipe-scaffolder) — byte-deterministic project scaffolding.
