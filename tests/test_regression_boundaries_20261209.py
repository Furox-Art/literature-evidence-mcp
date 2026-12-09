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


def test_mcp_port_validation(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("MCP_TRANSPORT", "streamable-http")
    monkeypatch.setenv("MCP_PORT", "99999")
    from literature_evidence_mcp import server as srv

    with pytest.raises(ValueError, match="MCP_PORT"):
        srv.main()
    monkeypatch.setenv("MCP_PORT", "notaport")
    with pytest.raises(ValueError, match="MCP_PORT"):
        srv.main()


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
