"""Regression tests for fulltext coverage, NFC matching, dedupe, and validation."""

from __future__ import annotations

import asyncio
import unicodedata

import pytest

from literature_evidence_mcp.core import ResearchClient, _as_paper
from literature_evidence_mcp.evidence_nli import decide as nli_decide
from literature_evidence_mcp.methodology import _locate
from literature_evidence_mcp.native import cpp_fixed_effect_meta_analysis

XML = """<article>
<front><abstract><p>AbstractParaText.</p>DirectAbstractWords.</abstract></front>
<body><sec><title>Sec</title><p>BodyPara.</p>
<table-wrap><label>Table 1</label><caption><p>CaptionPara</p>DirectCaptionWords</caption>
<table><tr><th>HeadCell</th><td>DataCell</td></tr></table></table-wrap>
<fig><label>Figure 1</label><caption>FigCaptionDirect</caption><p>FigPara</p></fig>
</sec></body></article>"""


def test_fulltext_emits_direct_caption_and_abstract_text() -> None:
    client = ResearchClient()

    async def fake_get(*args: object, **kwargs: object) -> bytes:
        return XML.encode()

    client._get = fake_get  # type: ignore[method-assign]
    result = asyncio.run(client.fulltext("PMC12345"))
    content = result["content"]
    assert "DirectAbstractWords" in content
    assert "DirectCaptionWords" in content
    assert "FigCaptionDirect" in content
    assert content.count("CaptionPara") == 1


def test_locate_matches_across_unicode_normalization_forms() -> None:
    nfd_text = unicodedata.normalize("NFD", "The Café study results")
    quote_nfc = unicodedata.normalize("NFC", "Café study")
    found = _locate(nfd_text, quote_nfc)
    assert found is not None
    start, end = found
    assert unicodedata.normalize("NFC", nfd_text[start:end]) == quote_nfc


def test_as_paper_tolerates_none_author() -> None:
    record = {
        "doi": "https://doi.org/10.1234/abc",
        "display_name": "Paper",
        "publication_year": 2020,
        "authorships": [{"author": None}, {"author": {"display_name": "Ada"}}],
        "primary_location": None,
    }
    paper = _as_paper(record, "openalex")
    assert "Ada" in paper["authors"]


def test_nli_tie_abstains() -> None:
    scores = {"contradiction": 0.5, "entailment": 0.5, "neutral": 0.0}
    assert nli_decide(scores, threshold=0.5, margin=0.0) == "INSUFFICIENT_MODEL_EVIDENCE"


def test_native_meta_rejects_non_finite_and_zero_se_before_extension() -> None:
    with pytest.raises(ValueError, match="finite"):
        cpp_fixed_effect_meta_analysis(
            [{"estimate": float("nan"), "standard_error": 1.0},
             {"estimate": 1.0, "standard_error": 1.0}])
    with pytest.raises(ValueError, match="standard_error"):
        cpp_fixed_effect_meta_analysis(
            [{"estimate": 1.0, "standard_error": 0.0},
             {"estimate": 1.0, "standard_error": 1.0}])
    with pytest.raises(ValueError, match="finite"):
        cpp_fixed_effect_meta_analysis(
            [{"estimate": 10**400, "standard_error": 1.0},
             {"estimate": 1.0, "standard_error": 1.0}])


def test_prisma_reviewer_identity_stripped_and_reason_disagreement_surfaced() -> None:
    from literature_evidence_mcp.prisma import dual_screen

    # Same identity after stripping must be refused as non-distinct.
    with pytest.raises(ValueError, match="distinct"):
        dual_screen([{
            "record_id": "r1",
            "reviewers": [
                {"reviewer_id": "alice", "decision": "exclude", "reason": "x"},
                {"reviewer_id": " alice ", "decision": "exclude", "reason": "y"},
            ],
        }])
    result = dual_screen([{
        "record_id": "r2",
        "reviewers": [
            {"reviewer_id": "alice", "decision": "exclude", "reason": "wrong population"},
            {"reviewer_id": "bob", "decision": "exclude", "reason": "wrong outcome"},
        ],
    }])
    assert result["excluded_records"] == 1
    assert result["exclusion_reason_disagreements"] == ["r2"]


def test_source_audit_rejects_span_without_span_id(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import hashlib as _hashlib

    from literature_evidence_mcp.source_audit import audit_pmc_paragraph_evidence

    fulltext = {
        "pmcid": "PMC12345",
        "sha256_xml": "a" * 64,
        "spans": [{"text": "hello world", "sha256_text": _hashlib.sha256(b"hello world").hexdigest()}],
        "truncated": False,
    }
    with pytest.raises((TypeError, ValueError), match="span_id"):
        audit_pmc_paragraph_evidence(fulltext, "outcome", "randomized_trial", [])


def test_graph_audit_deduplicates_identical_notices() -> None:
    from literature_evidence_mcp.graph_audit import publication_alerts

    notices = [
        {"paper_id": "10.1234/abc", "kind": "retraction", "source_id": "crossref:10.1234/abc"},
        {"paper_id": "10.1234/abc", "kind": "retraction", "source_id": "crossref:10.1234/abc"},
    ]
    result = publication_alerts([{"id": "10.1234/abc"}], [], notices)
    # publication_alerts returns alert dicts; duplicates would double them.
    alerts = result.get("alerts", result) if isinstance(result, dict) else result
    assert len(alerts) == 1


def test_go_cache_future_timestamp_is_not_fresh(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import hashlib
    import json as _json
    import time as _time

    from literature_evidence_mcp import go_records

    monkeypatch.setenv("LITERATURE_EVIDENCE_CACHE_DIR", str(tmp_path))
    query, limit = "alpha beta", 5
    key = hashlib.sha256(
        _json.dumps([query, limit], ensure_ascii=False).encode()).hexdigest()
    (tmp_path / (key + ".json")).write_text(
        _json.dumps({"timestamp": _time.time() + 10000,
                     "payload": {"status": "PROVIDER_RECORDS_ONLY_UNVERIFIED"}}),
        encoding="utf-8")

    async def fake_probe(q: str, l: int, mode: str = "records") -> dict:
        return {"status": "PROVIDER_RECORDS_ONLY_UNVERIFIED", "papers": []}

    monkeypatch.setattr(go_records, "go_probe_sources", fake_probe)
    result = asyncio.run(go_records.go_cached_papers(query, limit, ttl_seconds=0))
    assert result["cache_status"] == "FRESH_UNVERIFIED_DATA"


def test_mcp_port_validation(monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    # Invalid operator configuration is a clean CLI refusal (exit 2 with
    # the reason on stderr), not a ValueError traceback.
    monkeypatch.setenv("MCP_TRANSPORT", "streamable-http")
    monkeypatch.setenv("MCP_PORT", "99999")
    from literature_evidence_mcp import server as srv

    with pytest.raises(SystemExit) as exc99999:
        srv.main()
    assert exc99999.value.code == 2
    assert "MCP_PORT" in capsys.readouterr().err
    monkeypatch.setenv("MCP_PORT", "notaport")
    with pytest.raises(SystemExit) as excnotaport:
        srv.main()
    assert excnotaport.value.code == 2
    assert "MCP_PORT" in capsys.readouterr().err


def _crossref_item(doi: str, title: str) -> dict:
    return {
        "DOI": doi,
        "title": [title],
        "published": {"date-parts": [[2020]]},
        "container-title": ["Journal"],
        "author": [{"given": "Ada", "family": "Byron"}],
    }


def test_core_search_dedupes_same_provider_sources(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    async def fake_get(self, base, path, params=None, **kwargs):  # type: ignore[no-untyped-def]
        return {"message": {"items": [
            _crossref_item("10.1234/abc", "Title One"),
            _crossref_item("10.1234/abc", "Title Two"),
        ]}}

    monkeypatch.setattr(ResearchClient, "_get", fake_get)
    result = asyncio.run(ResearchClient().search("query", 10, sources=("crossref",)))
    paper = result["papers"][0]
    assert paper["sources"] == ["crossref"]
    assert not any(
        d["chosen_source"] == d["other_source"] for d in paper["metadata_disagreements"]
    )


def test_extended_search_dedupes_semantic_scholar_sources(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    async def fake_search(self, query, limit):  # type: ignore[no-untyped-def]
        return {
            "papers": [{
                "doi": "10.1234/abc", "title": "Title One", "year": 2020,
                "journal": "Journal", "sources": ["crossref"],
                "metadata_field_sources": {"title": "crossref"},
                "metadata_disagreements": [],
            }],
            "provider_status": {},
        }

    async def fake_get(self, base, path, params=None, **kwargs):  # type: ignore[no-untyped-def]
        item = {
            "title": "Title Two", "year": 2021, "venue": "Journal",
            "externalIds": {"DOI": "10.1234/abc"}, "authors": [],
            "abstract": None, "url": None, "paperId": "p1",
        }
        return {"data": [item, dict(item)]}

    from literature_evidence_mcp.extended_search import search_four_providers

    monkeypatch.setattr(ResearchClient, "search", fake_search)
    monkeypatch.setattr(ResearchClient, "_get", fake_get)
    result = asyncio.run(search_four_providers("query", 10))
    paper = result["papers"][0]
    assert paper["sources"] == ["crossref", "semantic_scholar"]
    title_disagreements = [d for d in paper["metadata_disagreements"] if d["field"] == "title"]
    assert len(title_disagreements) == 1


# --- Final hunt (2026-12-10): canonical hashing, strict verify parsing,
# --- bounded alerts/deadlines, recursion-proof provider handling.

def test_core_search_dedupes_count_is_exact(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    async def fake_get(self, base, path, params=None, **kwargs):  # type: ignore[no-untyped-def]
        return {"message": {"items": [
            _crossref_item("10.1234/abc", "Title One"),
            _crossref_item("10.1234/abc", "Title Two"),
        ]}}

    monkeypatch.setattr(ResearchClient, "_get", fake_get)
    result = asyncio.run(ResearchClient().search("query", 10, sources=("crossref",)))
    assert len(result["papers"]) == 1


def test_extended_search_dedupes_count_is_exact(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    async def fake_search(self, query, limit):  # type: ignore[no-untyped-def]
        return {
            "papers": [{
                "doi": "10.1234/abc", "title": "Title One", "year": 2020,
                "journal": "Journal", "sources": ["crossref"],
                "metadata_field_sources": {"title": "crossref"},
                "metadata_disagreements": [],
            }],
            "provider_status": {},
        }

    async def fake_get(self, base, path, params=None, **kwargs):  # type: ignore[no-untyped-def]
        item = {
            "title": "Title Two", "year": 2021, "venue": "Journal",
            "externalIds": {"DOI": "10.1234/abc"}, "authors": [],
            "abstract": None, "url": None, "paperId": "p1",
        }
        return {"data": [item, dict(item)]}

    from literature_evidence_mcp.extended_search import search_four_providers

    monkeypatch.setattr(ResearchClient, "search", fake_search)
    monkeypatch.setattr(ResearchClient, "_get", fake_get)
    result = asyncio.run(search_four_providers("query", 10))
    assert len(result["papers"]) == 1


def test_ledger_int_key_payload_round_trips(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from literature_evidence_mcp.core import EvidenceLedger

    ledger = EvidenceLedger(tmp_path / "ledger.jsonl")
    receipt = asyncio.run(ledger.append("test_kind", {2: "b", 10: "a"}))
    assert receipt["status"] == "RECORDED"
    assert ledger.verify()["status"] == "VALID"
    receipt2 = asyncio.run(ledger.append("test_kind", {1: "a", "b": 2}))
    assert receipt2["status"] == "RECORDED"
    assert ledger.verify()["status"] == "VALID"


def test_ledger_verify_rejects_nan_and_duplicate_keys(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import json as _json

    from literature_evidence_mcp.core import EvidenceLedger

    ledger = EvidenceLedger(tmp_path / "ledger.jsonl")
    entry = {
        "schema": "evidence-ledger-v1", "kind": "tool_call",
        "timestamp": "2026-01-01T00:00:00Z", "previous_hash": "0" * 64,
        "payload": {"x": float("nan")},
    }
    # Legacy-style hash (allow_nan default) so the NaN record is
    # self-consistent under the old permissive parsing: strict verify
    # must still refuse it.
    import hashlib as _hashlib

    entry["entry_hash"] = _hashlib.sha256(
        _json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()
    line = _json.dumps({**entry, "entry_hash": entry["entry_hash"]}, sort_keys=True)
    assert "NaN" in line
    (tmp_path / "ledger.jsonl").write_text(line + "\n", encoding="utf-8")
    assert ledger.verify()["status"].startswith("TAMPER")

    dup_line = (
        '{"entry_hash": "' + entry["entry_hash"] + '", "kind": "tool_call", "payload": {"a": 1}, '
        '"payload": {"a": 2}, "previous_hash": "' + "0" * 64 + '", '
        '"schema": "evidence-ledger-v1", "timestamp": "2026-01-01T00:00:00Z"}'
    )
    (tmp_path / "ledger.jsonl").write_text(dup_line + "\n", encoding="utf-8")
    assert ledger.verify()["status"].startswith("TAMPER")


def test_ledger_torn_tail_is_recovered_on_append(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from literature_evidence_mcp.core import EvidenceLedger

    path = tmp_path / "ledger.jsonl"
    ledger = EvidenceLedger(path)
    asyncio.run(ledger.append("tool_call", {"agent": "a"}))
    with path.open("ab") as fh:
        fh.write(b'{"entry_hash": "partial-torn-write')  # no newline, crashed write
    receipt = asyncio.run(ledger.append("tool_call", {"agent": "b"}))
    assert receipt["status"] == "RECORDED"
    assert receipt["entry_number"] == 2
    assert ledger.verify()["status"] == "VALID"


def test_ledger_append_deep_payload_is_value_error(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from literature_evidence_mcp.core import EvidenceLedger

    deep: object = 1
    for _ in range(20000):
        deep = [deep]
    ledger = EvidenceLedger(tmp_path / "ledger.jsonl")
    with pytest.raises(ValueError):
        asyncio.run(ledger.append("tool_call", {"args": deep}))


def test_graph_alerts_total_is_capped(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from literature_evidence_mcp import graph_audit

    monkeypatch.setattr(graph_audit, "MAX_TOTAL_ALERTS", 50)
    nodes = [{"id": f"n{i}"} for i in range(300)]
    edges = [
        {"cited_id": f"n{i}", "citing_id": f"n{i + 1}", "source_id": "s"}
        for i in range(299)
    ]
    notices = [
        {"paper_id": "n0", "kind": "retraction", "source_id": f"src-{i}"}
        for i in range(30)
    ]
    out = graph_audit.publication_alerts(nodes, edges, notices)
    assert len(out["alerts"]) == 50
    assert out["alerts_truncated"] is True


def test_provider_deep_json_is_provider_error() -> None:
    import httpx

    from literature_evidence_mcp.core import ProviderError, ResearchClient

    def handler(request):  # type: ignore[no-untyped-def]
        depth = 200_000
        return httpx.Response(200, content=b"[" * depth + b"]" * depth)

    async def run() -> None:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = ResearchClient(http_client)
            with pytest.raises(ProviderError):
                await client._get("https://api.crossref.org", "/works")

    asyncio.run(run())


def test_fulltext_deep_xml_is_provider_error() -> None:
    from literature_evidence_mcp.core import ProviderError, ResearchClient

    deep = "<abstract>" + "<div>" * 3000 + "deep text" + "</div>" * 3000 + "</abstract>"
    xml = f"<article><front>{deep}</front><body><p>Body.</p></body></article>".encode()

    client = ResearchClient()

    async def fake_get(*args: object, **kwargs: object) -> bytes:
        return xml

    client._get = fake_get  # type: ignore[method-assign]
    with pytest.raises(ProviderError):
        asyncio.run(client.fulltext("PMC12345"))


def test_find_assets_tolerates_wrong_type_fields() -> None:
    from literature_evidence_mcp.core import ResearchClient

    client = ResearchClient()

    async def fake_paper(doi: str) -> dict:
        return {"raw_fields": {"link": 123, "relation": []}}

    client.paper = fake_paper  # type: ignore[method-assign]
    out = asyncio.run(client.find_assets("10.1234/abc"))
    assert out["status"] == "METADATA_ONLY"
    assert out["links"] == []
    assert out["relations"] == {}


def test_openalex_bool_positions_do_not_overwrite() -> None:
    record = {
        "doi": "https://doi.org/10.1234/ABC",
        "display_name": "T",
        "publication_year": 2024,
        "authorships": [],
        "primary_location": None,
        "id": "W1",
        "abstract_inverted_index": {"A": [1], "B": [True], "C": [0]},
    }
    paper = _as_paper(record, "openalex")
    assert paper["abstract"] == "C A"


def test_methodology_huge_int_and_unhashable_domain_are_typed() -> None:
    from literature_evidence_mcp.methodology import (
        audit_methodology_evidence,
        audit_statistical_fields,
    )

    with pytest.raises(ValueError):
        audit_statistical_fields([{"p_value": 10**400}])
    with pytest.raises(ValueError):
        audit_methodology_evidence(
            "study", "outcome", "randomized_trial", "some source text here",
            [{"domain": [], "answer": "reported_yes", "quote": "some source text"}],
        )


def test_locate_unicode_boundaries() -> None:
    nfd_text = unicodedata.normalize("NFD", "각한 trial 결과")
    assert _locate(nfd_text, "각한") is not None
    decomposed = "e\u0301abc def"
    assert _locate(decomposed, "abc") is None


def test_go_records_invalid_cache_timestamps_are_misses(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import time as _time

    from literature_evidence_mcp import go_records

    monkeypatch.setenv("LITERATURE_EVIDENCE_CACHE_DIR", str(tmp_path))

    async def fake_probe(query, limit, mode="records"):  # type: ignore[no-untyped-def]
        return {"status": "PROVIDER_RECORDS_ONLY_UNVERIFIED", "papers": []}

    monkeypatch.setattr(go_records, "go_probe_sources", fake_probe)

    cache_dir = tmp_path
    import hashlib as _hashlib
    import json as _json

    key = _hashlib.sha256(
        _json.dumps(["valid query", 5], ensure_ascii=False).encode()
    ).hexdigest()
    (cache_dir / (key + ".json")).write_text(
        _json.dumps({"timestamp": 10**400, "payload": {"status": "STALE"}}),
        encoding="utf-8",
    )
    out = asyncio.run(go_records.go_cached_papers("valid query", 5, ttl_seconds=3600))
    assert out["status"] == "PROVIDER_RECORDS_ONLY_UNVERIFIED"

    (cache_dir / "last-request.txt").write_text("inf", encoding="ascii")
    (cache_dir / (key + ".json")).unlink(missing_ok=True)
    out2 = asyncio.run(go_records.go_cached_papers("valid query", 5, ttl_seconds=0))
    assert out2["status"] == "PROVIDER_RECORDS_ONLY_UNVERIFIED"
    assert _time.time() > 0


def test_nli_decide_and_wrong_hash_are_typed(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from literature_evidence_mcp import evidence_nli
    from literature_evidence_mcp.evidence_nli import assess_evidence_nli

    with pytest.raises(ValueError):
        nli_decide({"entailment": 10**400, "neutral": 0.0, "contradiction": 0.0})

    model_dir = tmp_path / "model"
    model_dir.mkdir()
    (model_dir / "model.safetensors").write_bytes(b"wrong weights")
    monkeypatch.setenv("LITERATURE_EVIDENCE_NLI_MODEL_DIR", str(model_dir))
    evidence_nli._load_model.cache_clear()
    try:
        out = assess_evidence_nli("a claim here", "evidence text here", "src-1")
    finally:
        evidence_nli._load_model.cache_clear()
    assert out["status"] != "MODEL_PREDICTION_NOT_SCIENTIFIC_PROOF"
    assert out["verdict"] == "INSUFFICIENT_MODEL_EVIDENCE"


def test_provider_total_deadline_is_enforced(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import httpx

    from literature_evidence_mcp import core as core_module
    from literature_evidence_mcp.core import ProviderError, ResearchClient

    monkeypatch.setattr(core_module, "REQUEST_DEADLINE_S", -1.0)

    def handler(request):  # type: ignore[no-untyped-def]
        return httpx.Response(200, content=b'{"works": []}')

    async def run() -> None:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = ResearchClient(http_client)
            with pytest.raises(ProviderError, match="timed out"):
                await client._get("https://api.crossref.org", "/works")

    asyncio.run(run())


def test_fulltext_parse_recursion_is_provider_error(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import defusedxml.ElementTree as ET

    from literature_evidence_mcp.core import ProviderError, ResearchClient

    def boom(raw):  # type: ignore[no-untyped-def]
        raise RecursionError("deep")

    monkeypatch.setattr(ET, "fromstring", boom)
    client = ResearchClient()

    async def fake_get(*args: object, **kwargs: object) -> bytes:
        return b"<article><body><p>x</p></body></article>"

    client._get = fake_get  # type: ignore[method-assign]
    with pytest.raises(ProviderError):
        asyncio.run(client.fulltext("PMC12345"))


def test_fulltext_figure_without_caption() -> None:
    from literature_evidence_mcp.core import ResearchClient

    xml = (
        b"<article><front><abstract><p>Abs.</p></abstract></front>"
        b"<body><fig><p>FigParaOnly</p></fig></body></article>"
    )
    client = ResearchClient()

    async def fake_get(*args: object, **kwargs: object) -> bytes:
        return xml

    client._get = fake_get  # type: ignore[method-assign]
    out = asyncio.run(client.fulltext("PMC12345"))
    assert "FigParaOnly" in str(out)


def test_ledger_torn_tail_variants(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from literature_evidence_mcp.core import EvidenceLedger

    # Whole file is one unterminated torn line: truncate to empty.
    path = tmp_path / "ledger.jsonl"
    path.write_bytes(b'{"entry_hash": "never-committed')
    ledger = EvidenceLedger(path)
    receipt = asyncio.run(ledger.append("tool_call", {"agent": "a"}))
    assert receipt["entry_number"] == 1
    assert ledger.verify()["status"] == "VALID"

    # Torn tail longer than one scan chunk: the backward scan iterates.
    with path.open("ab") as fh:
        fh.write(b"x" * 70000)
    receipt2 = asyncio.run(ledger.append("tool_call", {"agent": "b"}))
    assert receipt2["entry_number"] == 2
    assert ledger.verify()["status"] == "VALID"


def test_ledger_append_hash_recursion_is_value_error(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from literature_evidence_mcp.core import EvidenceLedger

    def boom(entry):  # type: ignore[no-untyped-def]
        raise RecursionError("deep")

    monkeypatch.setattr(EvidenceLedger, "_hash", staticmethod(boom))
    ledger = EvidenceLedger(tmp_path / "ledger.jsonl")
    with pytest.raises(ValueError, match="nesting"):
        asyncio.run(ledger.append("tool_call", {"agent": "a"}))


def test_native_fixed_effect_input_validation_branches() -> None:
    from literature_evidence_mcp.native import cpp_random_effects_meta

    ok = {"estimate": 1.0, "standard_error": 1.0}
    with pytest.raises(ValueError, match="finite"):
        cpp_random_effects_meta([{"estimate": 10**400, "standard_error": 1}, ok, ok])
    with pytest.raises(ValueError, match="finite"):
        cpp_random_effects_meta([{"estimate": float("inf"), "standard_error": 1}, ok, ok])
    with pytest.raises(ValueError, match="positive"):
        cpp_random_effects_meta([{"estimate": 1.0, "standard_error": 0}, ok, ok])


def test_pdf_post_extraction_limit_branch(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import base64

    from literature_evidence_mcp.pdf_audit import audit_pdf_page

    class FakePage:
        def __init__(self):
            self.chars = ["x"]

        def extract_text(self):
            return "a" * 250001

    class FakePDF:
        def __init__(self):
            self.pages = [FakePage()]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

    monkeypatch.setattr(
        "literature_evidence_mcp.pdf_audit.pdfplumber.open", lambda contents: FakePDF()
    )
    fake = base64.b64encode(b"%PDF-1.4\\nopaque bytes").decode()
    with pytest.raises(ValueError, match="Page text limit"):
        audit_pdf_page(fake, 1, "source")


def test_verify_citation_non_string_title_mismatches(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from literature_evidence_mcp import server

    class FakeResearch:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def paper(self, doi):
            return {"paper": {"title": 12345}, "checked_at": "2026-01-01T00:00:00Z"}

    monkeypatch.setattr(server, "ResearchClient", FakeResearch)
    out = asyncio.run(server.verify_citation("10.1234/abc", "Some Title"))
    assert out["status"] == "TITLE_MISMATCH"
    assert out["crossref_title"] == ""


def test_go_cache_write_failure_cleans_temp(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from literature_evidence_mcp import go_records

    monkeypatch.setenv("LITERATURE_EVIDENCE_CACHE_DIR", str(tmp_path))

    async def fake_probe(query, limit, mode="records"):  # type: ignore[no-untyped-def]
        return {"status": "PROVIDER_RECORDS_ONLY_UNVERIFIED", "papers": []}

    monkeypatch.setattr(go_records, "go_probe_sources", fake_probe)

    def fail_replace(src, dst):  # type: ignore[no-untyped-def]
        raise OSError("replace refused")

    def fail_unlink(path):  # type: ignore[no-untyped-def]
        raise OSError("unlink refused")

    monkeypatch.setattr(go_records.os, "replace", fail_replace)
    monkeypatch.setattr(go_records.os, "unlink", fail_unlink)
    with pytest.raises(OSError, match="replace refused"):
        asyncio.run(go_records.go_cached_papers("valid query", 5, ttl_seconds=3600))


def test_server_main_invalid_env_exits_two(monkeypatch) -> None:
    from literature_evidence_mcp import server

    monkeypatch.setenv("MCP_TRANSPORT", "bogus")
    with pytest.raises(SystemExit) as excinfo:
        server.main()
    assert excinfo.value.code == 2
