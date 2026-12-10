"""MCP v2 interface for research primitives.

Deliberately refuses to synthesize scientific truth from bibliographic metadata.
"""
from __future__ import annotations

import os
import sys
import unicodedata

from mcp.server import MCPServer

from literature_evidence_mcp import __version__
from literature_evidence_mcp.appraisal import grade_domain_record, risk_of_bias_review
from literature_evidence_mcp.bibliography import export_bibliography_records
from literature_evidence_mcp.bm25_retrieval import rank_supplied_evidence
from literature_evidence_mcp.citation_traversal import traverse_citations
from literature_evidence_mcp.core import (
    EvidenceLedger,
    ResearchClient,
    compare_metadata,
    evidence_graph,
    normalize_doi,
    screen_methodology,
    verify_quote,
)
from literature_evidence_mcp.evidence_nli import assess_evidence_nli
from literature_evidence_mcp.extended_search import search_four_providers
from literature_evidence_mcp.go_records import go_cached_papers
from literature_evidence_mcp.graph_audit import crossref_notice_chain, publication_alerts
from literature_evidence_mcp.methodology import (
    audit_methodology_evidence,
    audit_statistical_fields,
)
from literature_evidence_mcp.native import (
    cpp_fixed_effect_meta_analysis,
    cpp_random_effects_meta,
    go_probe_sources,
    rust_locate,
)
from literature_evidence_mcp.nli_challenger import assess_candidate
from literature_evidence_mcp.pdf_audit import audit_pdf_page
from literature_evidence_mcp.prisma import dual_screen
from literature_evidence_mcp.prisma_flow import review_flow
from literature_evidence_mcp.source_audit import audit_pmc_paragraph_evidence

mcp = MCPServer("Literature Evidence MCP", version=__version__)


@mcp.tool()
async def search_literature(query: str, limit_per_source: int = 10) -> dict:
    """Search OpenAlex, Europe PMC, Crossref; deduplicate DOI and report each provider error."""
    async with ResearchClient() as researcher:
        return await researcher.search(query, limit_per_source)


@mcp.tool()
async def search_literature_extended(query: str, limit_per_source: int = 10) -> dict:
    """Search four sources, including optional Semantic Scholar; never claim exhaustive recall."""
    return await search_four_providers(query, limit_per_source)


@mcp.tool()
async def expand_citation_chain(seed_doi: str, max_depth: int = 1,
                                max_per_direction: int = 5, directions: str = "both") -> dict:
    """Bounded OpenAlex citation links, forward/backward; edges remain unverified metadata."""
    return await traverse_citations(seed_doi, max_depth, max_per_direction, directions)


@mcp.tool()
async def get_paper(doi: str) -> dict:
    """Get Crossref DOI metadata and source links; does NOT validate scientific conclusions."""
    async with ResearchClient() as researcher:
        return await researcher.paper(doi)


@mcp.tool()
async def verify_citation(doi: str, claimed_title: str) -> dict:
    """Verify bibliographic DOI/title match in Crossref (not validity of the publication)."""
    if not 1 <= len(claimed_title.strip()) <= 700:
        raise ValueError("Provide a 1–700 character citation title")
    async with ResearchClient() as researcher:
        record = await researcher.paper(doi)
    authoritative_title = record["paper"].get("title")
    if not isinstance(authoritative_title, str):
        authoritative_title = ""
    compact = lambda v: " ".join(unicodedata.normalize("NFC", v).casefold().split()).strip(" .")
    equal = compact(authoritative_title) == compact(claimed_title)
    return {"doi": normalize_doi(doi), "status": "BIBLIOGRAPHIC_MATCH" if equal else "TITLE_MISMATCH",
            "claimed_title": claimed_title, "crossref_title": authoritative_title,
            "scientific_content_verified": False, "checked_at": record["checked_at"]}


@mcp.tool()
async def check_retraction(doi: str) -> dict:
    """Inspect Crossref updated-by/update-to and Retraction Watch-linked updates; absence is inconclusive."""
    async with ResearchClient() as researcher:
        return await researcher.retraction(doi)


@mcp.tool()
async def read_fulltext(pmcid: str, max_chars: int = 30000) -> dict:
    """Read OA full-text XML by PMCID from Europe PMC, with source hash and truncation flag."""
    async with ResearchClient() as researcher:
        return await researcher.fulltext(pmcid, max_chars)


@mcp.tool()
async def verify_source_quote(pmcid: str, quote: str, max_chars: int = 30000) -> dict:
    """Retrieve Europe PMC full text and locate quote in source paragraphs, abstracts,
    tables and figure captions; max_chars configures retrieval truncation. NOT a scientific verdict."""
    async with ResearchClient() as researcher:
        return await researcher.source_quote(pmcid, quote, max_chars)


@mcp.tool()
def verify_claim(quote: str, source_text: str, source_id: str) -> dict:
    """Check literal quote presence. This cannot scientifically verify a claim."""
    return verify_quote(quote, source_text, source_id)


@mcp.tool()
def assess_methodology(source_text: str, source_id: str) -> dict:
    """Transparent phrase screening only; NOT a RoB-2, GRADE, or statistical audit."""
    return screen_methodology(source_text, source_id)


@mcp.tool()
def audit_methodology(
    study_id: str, outcome: str, study_design: str, source_text: str,
    annotations: list[dict],
) -> dict:
    """Audit traceability of outcome-specific, user-annotated methods evidence.

    Quotes are checked against supplied raw text. Labels are never scientifically
    validated. Human RoB2/ROBINS-I assessment remains necessary.
    """
    return audit_methodology_evidence(
        study_id, outcome, study_design, source_text, annotations,
    )


@mcp.tool()
async def audit_pmc_methodology(
    pmcid: str, outcome: str, study_design: str,
    annotations: list[dict],
) -> dict:
    """Fetch Europe PMC XML and validate user annotations against direct JATS paragraphs.

    No scientific conclusion, risk-of-bias judgement or absence claim is inferred.
    """
    async with ResearchClient() as researcher:
        fulltext = await researcher.fulltext(pmcid)
    return audit_pmc_paragraph_evidence(fulltext, outcome, study_design, annotations)


@mcp.tool()
def check_statistical_reporting(records: list[dict]) -> dict:
    """Find mechanically inconsistent p values/CIs/sample-size entries, not test results."""
    return audit_statistical_fields(records)


@mcp.tool()
def export_bibliography(papers: list[dict], output_format: str = "bibtex") -> dict:
    """Export supplied metadata as BibTeX/RIS/CSL-JSON; NOT scientific verification."""
    return export_bibliography_records(papers, output_format)


@mcp.tool()
def compare_studies(papers: list[dict]) -> dict:
    """Compare supplied bibliographic metadata; no inferred theoretical disagreements."""
    return compare_metadata(papers)


@mcp.tool()
async def find_data_and_code(doi: str) -> dict:
    """Find Crossref links to supplements/data/software, if registered; do not fetch them."""
    async with ResearchClient() as researcher:
        return await researcher.find_assets(doi)


@mcp.tool()
def build_evidence_graph(nodes: list[dict], edges: list[dict]) -> dict:
    """Validate user-supplied evidence graph with traceable evidence identifiers."""
    return evidence_graph(nodes, edges)


@mcp.tool()
async def log_review_search(query: str, limit_per_source: int = 10) -> dict:
    """Search + log reproducible search records; NOT an exhaustive systematic review."""
    async with ResearchClient() as researcher:
        result = await researcher.search(query, limit_per_source)
    receipt = await EvidenceLedger().append("review_search", result)
    return {"search": result, "evidence_record": receipt,
            "stage": "SEARCH_LOG_ONLY", "notice": "PRISMA screening/extraction not implemented."}


@mcp.tool()
async def export_evidence(kind: str, payload: dict) -> dict:
    """Append a JSON evidence record to local hash-chained JSONL ledger."""
    return await EvidenceLedger().append(kind, payload)


@mcp.tool()
def verify_evidence_ledger() -> dict:
    """Check local JSONL ledger integrity; cannot detect replacement of the entire ledger."""
    return EvidenceLedger().verify()


@mcp.tool()
def rust_locate_quote(source_text: str, quote: str) -> dict:
    """Opt-in Rust PyO3 literal quote match, no interpretation of scientific meaning."""
    return rust_locate(source_text, quote)


@mcp.tool()
async def go_parallel_provider_status(query: str, limit: int = 5) -> dict:
    """Opt-in concurrent Go status probe for three fixed literature APIs."""
    return await go_probe_sources(query, limit)


@mcp.tool()
def cpp_fixed_effect_meta(studies: list[dict]) -> dict:
    """Opt-in C++ fixed-effect numerical pooling; heterogeneity/bias not assessed."""
    return cpp_fixed_effect_meta_analysis(studies)


@mcp.tool()
def record_risk_of_bias(framework: str, study_id: str, outcome: str, reviewers: list[dict],
                        effect_of_interest: str = "") -> dict:
    """Record two human RoB2/ROBINS-I V2 Nov-2025 appraisals, flag disagreements."""
    return risk_of_bias_review(framework, study_id, outcome, reviewers, effect_of_interest)


@mcp.tool()
def record_grade(outcome: str, design: str, down: dict, up: dict, reviewer_id: str, rationale: str) -> dict:
    """Record human GRADE reasoning without inferring a validated certainty score."""
    return grade_domain_record(outcome, design, down, up, reviewer_id, rationale)


@mcp.tool()
def prisma_dual_screen(records: list[dict]) -> dict:
    """Two independent reviewer screening decisions and one-stage PRISMA flow counts."""
    return dual_screen(records)


@mcp.tool()
def pdf_page_provenance(pdf_base64: str, page_number: int, quote: str) -> dict:
    """User-supplied PDF: page hash, quote offsets, table and image bounding boxes."""
    return audit_pdf_page(pdf_base64, page_number, quote)


@mcp.tool()
def propagation_alerts(nodes: list[dict], edges: list[dict], notices: list[dict]) -> dict:
    """Source-linked correction/retraction alerts without treating citations as retractions."""
    return publication_alerts(nodes, edges, notices)


@mcp.tool()
def cpp_random_effects(studies: list[dict], leave_one_out: bool = False) -> dict:
    """DerSimonian-Laird, Q, I², tau², approximate interval and leave-one-out."""
    return cpp_random_effects_meta(studies, leave_one_out)




@mcp.tool()
async def go_literature_records(query: str, limit: int = 5, ttl_seconds: int = 3600) -> dict:
    """Opt-in Go metadata retrieval, local cache and five-second request gate."""
    return await go_cached_papers(query, limit, ttl_seconds)




@mcp.tool()
def prisma_review_flow(identified: dict, records: list[dict], checklist: dict) -> dict:
    """Auditable PRISMA identification/screening and explicit missing full-text stages."""
    return review_flow(identified, records, checklist)




@mcp.tool()
async def crossref_update_alerts(dois: list[str], edges: list[dict]) -> dict:
    """Fetch Crossref publication notices and flag citation descendants for review."""
    return await crossref_notice_chain(dois, edges)



@mcp.tool()
def bm25_rank_evidence(query: str, documents: list[dict], top_k: int = 10) -> dict:
    """Opt-in BM25 of caller-supplied abstracts; never certifies scientific support."""
    return rank_supplied_evidence(query, documents, top_k)


@mcp.tool()
def nli_assess_evidence(claim: str, evidence: str, source_id: str,
                        threshold: float = 0.70, margin: float = 0.15) -> dict:
    """Offline pinned NLI support/refute/insufficient MODEL estimate; never verified truth."""
    return assess_evidence_nli(claim, evidence, source_id, threshold, margin)


@mcp.tool()
def nli_assess_challenger_evidence(
    claim: str, evidence: str, source_id: str, candidate: str,
) -> dict:
    """Explicitly selected, locally pinned experimental NLI; never scientific proof."""
    return assess_candidate(claim, evidence, source_id, candidate)


def main() -> None:
    try:
        transport = os.getenv("MCP_TRANSPORT", "stdio").lower()
        if transport not in {"stdio", "streamable-http"}:
            raise ValueError("MCP_TRANSPORT must be stdio or streamable-http")
        if transport == "streamable-http":
            # Localhost only by default. Do not expose remotely without an auth/reverse proxy.
            raw_port = os.getenv("MCP_PORT", "8000")
            try:
                port = int(raw_port)
            except ValueError:
                raise ValueError(
                    f"MCP_PORT must be an integer, got {raw_port[:80]!r}"
                ) from None
            if not 1 <= port <= 65535:
                raise ValueError(f"MCP_PORT must be between 1 and 65535, got {port}")
            mcp.run(transport="streamable-http", host="127.0.0.1", port=port)
        else:
            mcp.run()
    except ValueError as exc:
        # Invalid operator configuration is a clean CLI refusal (exit 2),
        # not a traceback.
        print(f"literature-evidence-mcp: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
