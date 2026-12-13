"""Testable research primitives; no model-generated scientific verdicts.

All external values are untrusted. Provider records are metadata, not evidence of truth.
Network requests are restricted to fixed provider origins and fixed API routes.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import time
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from filelock import FileLock

from literature_evidence_mcp import __version__
from literature_evidence_mcp.methodology import _locate

CROSSREF = "https://api.crossref.org"
OPENALEX = "https://api.openalex.org"
EUROPE_PMC = "https://www.ebi.ac.uk"
SEMANTIC_SCHOLAR = "https://api.semanticscholar.org"
USER_AGENT = f"LiteratureEvidenceMCP/{__version__} (scholarly-metadata-client)"
DOI_RE = re.compile(r"^10\.\d{4,9}/\S{1,240}$", re.IGNORECASE)
PMCID_RE = re.compile(r"^PMC[0-9]{1,15}$", re.IGNORECASE)
RETR_TYPES = {"retraction", "withdrawal", "removed", "partial_retraction", "removal"}
MAX_QUERY = 600
MAX_TEXT = 30_000
MIN_QUOTE = 3
MAX_QUOTE = 1000
#: Total wall-clock budget for one provider request (all retries and the
#: body stream). httpx.Timeout is per-operation: a provider dripping one
#: chunk every few seconds would otherwise pin the tool call indefinitely
#: while staying under the byte cap.
REQUEST_DEADLINE_S = 60.0


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key {key!r}")
        obj[key] = value
    return obj


def _reject_constant(value: str) -> Any:
    raise ValueError(f"invalid JSON constant {value}")


def _strict_json_loads(text: str) -> Any:
    """JSON parse that refuses duplicate keys and NaN/Infinity constants.

    Plain ``json.loads`` silently keeps the last duplicate and accepts
    ``NaN``/``Infinity`` — both must not verify as ledger records, because
    the writer never emits them (``allow_nan=False`` on every write).
    """
    return json.loads(
        text, object_pairs_hook=_no_duplicate_keys, parse_constant=_reject_constant
    )


class ProviderError(RuntimeError):
    """A provider failed; explicitly distinguished from no results."""


def normalize_doi(value: str) -> str:
    value = value.strip()
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", "", value, flags=re.IGNORECASE)
    if not DOI_RE.fullmatch(value) or any(c in value for c in "?#\\"):
        raise ValueError("Expected a valid DOI (10.<registrant>/<suffix>)")
    return value.lower()


def _query(value: str) -> str:
    value = value.strip()
    if not 2 <= len(value) <= MAX_QUERY:
        raise ValueError("Query must be 2–600 characters")
    return value


def _limit(value: int, upper: int = 20) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= upper:
        raise ValueError(f"Limit must be an integer from 1 to {upper}")
    return value


def _utcnow() -> str:
    return datetime.now(UTC).isoformat()


def _update_rows(value: Any) -> list[dict[str, Any]]:
    """Normalize a Crossref update relation; provider values are untrusted."""
    if not isinstance(value, list):
        return []
    rows = []
    for entry in value:
        if not isinstance(entry, dict):
            continue
        updated = entry.get("updated")
        date_parts = updated.get("date-parts") if isinstance(updated, dict) else None
        rows.append({"type": str(entry.get("type") or "").lower(),
                     "doi": entry.get("DOI"),
                     "source": entry.get("source"),
                     "date": date_parts})
    return rows


def _authors_crossref(record: dict) -> list[str]:
    return [" ".join(p for p in [a.get("given"), a.get("family")] if p)
            for a in record.get("author", [])[:25] if isinstance(a, dict)]


def _as_paper(record: dict, provider: str) -> dict:
    if provider == "crossref":
        title = record.get("title") or []
        dates = (record.get("published") or {}).get("date-parts") or [[]]
        year = (dates[0][0] if isinstance(dates, list) and dates
                and isinstance(dates[0], list) and dates[0] else None)
        container = record.get("container-title") or []
        return {"doi": (record.get("DOI") or "").lower() or None,
                "doi_provider_value": record.get("DOI"),
                "title": next((t for t in title if isinstance(t, str)), None)
                if isinstance(title, list) else None,
                "year": year, "authors": _authors_crossref(record),
                "journal": next((c for c in container if isinstance(c, str)), None)
                if isinstance(container, list) else None,
                "source": provider, "url": record.get("URL"), "abstract": None,
                "source_id": record.get("DOI")}
    if provider == "openalex":
        index = record.get("abstract_inverted_index") or {}
        tokens: dict[int, str] = {}
        for word, positions in index.items():
            for p in positions:
                # type() rather than isinstance: True == 1 would otherwise
                # overwrite the genuine token at position 1.
                if type(p) is int and 0 <= p < 50_000:
                    tokens[p] = word
        abstract = " ".join(tokens[i] for i in sorted(tokens)) if tokens else None
        return {"doi": ((record.get("doi") or "").removeprefix("https://doi.org/").lower() or None),
                "doi_provider_value": record.get("doi"),
                "title": record.get("display_name") or record.get("title"),
                "year": record.get("publication_year"),
                "authors": [((x.get("author") or {}).get("display_name"))
                            for x in record.get("authorships", [])[:25] if isinstance(x, dict)],
                "journal": (record.get("primary_location") or {}).get("source", {}).get("display_name")
                if (record.get("primary_location") or {}).get("source") else None,
                "source": provider, "url": record.get("id"),
                "abstract": abstract, "source_id": record.get("id")}
    if provider == "europepmc":
        return {"doi": (record.get("doi") or "").lower() or None,
                "doi_provider_value": record.get("doi"),
                "title": record.get("title"), "year": record.get("pubYear"),
                "authors": (record.get("authorString") or "").split(", ")[:25],
                "journal": record.get("journalTitle"), "source": provider,
                "url": f"https://europepmc.org/article/{record.get('source', 'MED')}/{record.get('id')}"
                if record.get("id") else None,
                "abstract": None, "source_id": record.get("id"),
                "pmcid": record.get("pmcid")}
    raise ValueError("Unknown source")


class ResearchClient:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self._client = client
        self._owned = client is None

    async def __aenter__(self):
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(15.0), follow_redirects=False,
                headers={"User-Agent": USER_AGENT,
                         "Accept": "application/json"},
                limits=httpx.Limits(max_connections=10),
            )
        return self

    async def __aexit__(self, exc_type, exc, tb):
        if self._owned and self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _get(self, base: str, path: str, params: dict | None = None,
                   *, xml: bool = False) -> Any:
        if base not in {CROSSREF, OPENALEX, EUROPE_PMC, SEMANTIC_SCHOLAR}:
            raise ValueError("Unapproved provider origin")
        if not path.startswith("/") or ".." in path or path.startswith("//"):
            raise ValueError("Unapproved API path")
        # Provider-specific allowlist prevents server-side arbitrary URL retrieval.
        allowed = {
            CROSSREF: path == "/works" or path.startswith("/works/"),
            OPENALEX: path == "/works" or path.startswith("/works/"),
            EUROPE_PMC: path == "/europepmc/webservices/rest/search" or bool(
                re.fullmatch(r"/europepmc/webservices/rest/PMC[0-9]{1,15}/fullTextXML", path)
            ),
            SEMANTIC_SCHOLAR: path == "/graph/v1/paper/search",
        }
        if not allowed[base]:
            raise ValueError("Unapproved API route")
        if self._client is None:
            raise RuntimeError("Use ResearchClient with async with")
        deadline = time.monotonic() + REQUEST_DEADLINE_S
        last_retry_status: int | None = None
        for attempt in range(3):
            try:
                # Stream and cap bytes before buffering any untrusted provider response.
                # Europe PMC fullTextXML rejects the default JSON Accept header (HTTP 406).
                headers = {"Accept": "application/xml"} if xml else {}
                if base == SEMANTIC_SCHOLAR and os.getenv("SEMANTIC_SCHOLAR_API_KEY"):
                    headers["x-api-key"] = os.environ["SEMANTIC_SCHOLAR_API_KEY"]
                async with self._client.stream(
                    "GET", base + path, params=params, headers=headers,
                ) as response:
                    if response.status_code in {429, 500, 502, 503, 504}:
                        last_retry_status = response.status_code
                        if attempt < 2:
                            await asyncio.sleep(0.2 * (2**attempt))
                        continue  # After the third attempt the loop reports retry exhaustion.
                    response.raise_for_status()
                    cap = 4_000_000 if xml else 2_000_000
                    chunks, total = [], 0
                    async for chunk in response.aiter_bytes():
                        if time.monotonic() > deadline:
                            raise ProviderError(
                                "Provider response timed out (total deadline exceeded)"
                            )
                        total += len(chunk)
                        if total > cap:
                            raise ProviderError("Provider response is too large")
                        chunks.append(chunk)
                    body = b"".join(chunks)
                    return body if xml else json.loads(body)
            except ProviderError:
                raise
            except (httpx.RequestError, httpx.HTTPStatusError, ValueError,
                    RecursionError) as exc:
                if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 404:
                    raise ProviderError("Provider did not find this record") from exc
                raise ProviderError(f"Provider request failed: {type(exc).__name__}") from exc
        raise ProviderError(f"Provider retry limit reached (HTTP {last_retry_status})")

    async def search(self, query: str, limit: int = 10,
                     sources: tuple[str, ...] = ("openalex", "europepmc", "crossref")) -> dict:
        query, limit = _query(query), _limit(limit, 20)
        sources = tuple(dict.fromkeys(sources))
        if not sources or not set(sources) <= {"openalex", "europepmc", "crossref"}:
            raise ValueError("Unsupported literature provider")

        async def one(source: str):
            try:
                if source == "openalex":
                    params = {"search.title_abstract_keywords": query, "per_page": limit}
                    if os.getenv("OPENALEX_API_KEY"):
                        params["api_key"] = os.environ["OPENALEX_API_KEY"]
                    raw = (await self._get(OPENALEX, "/works", params)).get("results", [])
                elif source == "crossref":
                    raw = (await self._get(CROSSREF, "/works", {
                        "query.bibliographic": query, "rows": limit})).get("message", {}).get("items", [])
                else:
                    raw = (await self._get(EUROPE_PMC, "/europepmc/webservices/rest/search", {
                        "query": query, "pageSize": limit, "format": "json"})).get("resultList", {}).get("result", [])
                return source, {"status": "OK", "count": len(raw)}, [_as_paper(x, source) for x in raw]
            except (ProviderError, KeyError, TypeError, AttributeError, ValueError) as exc:
                return source, {"status": "ERROR", "error": str(exc)}, []

        collected = await asyncio.gather(*(one(source) for source in sources))
        dedup: dict[str, dict] = {}
        provider_status: dict[str, dict] = {}
        for source, status, papers in collected:
            provider_status[source] = status
            for ordinal, paper in enumerate(papers):
                # Provider DOIs are untrusted metadata. Only syntactically valid
                # normalized DOIs may identify a work across multiple providers.
                raw_doi = paper.get("doi")
                if raw_doi:
                    try:
                        paper["doi"] = normalize_doi(raw_doi)
                    except (ValueError, TypeError, AttributeError):
                        paper["doi"] = None
                        paper["doi_status"] = "INVALID_PROVIDER_DOI_NOT_RESOLVED"
                        paper["doi_raw"] = paper["doi_provider_value"]
                    else:
                        paper["doi_status"] = "SYNTAX_VALID_NOT_RESOLVED"
                else:
                    paper["doi_status"] = "MISSING"
                # A title or provider ID is not sufficient to prove two works
                # identical. Never collapse DOI-less records merely by title.
                key = paper["doi"] or f"no-doi:{source}:{ordinal}"
                if key not in dedup:
                    dedup[key] = {
                        **paper,
                        "sources": [source],
                        "metadata_field_sources": {
                            field: source for field in ("title", "year", "journal")
                            if paper.get(field)
                        },
                        "metadata_disagreements": [],
                    }
                else:
                    chosen = dedup[key]
                    already_source = source in chosen["sources"]
                    if not already_source:
                        chosen["sources"].append(source)
                    for field in ("title", "abstract", "year", "journal"):
                        previous, incoming = chosen.get(field), paper.get(field)
                        if not previous and incoming:
                            chosen[field] = incoming
                            if field != "abstract":
                                chosen["metadata_field_sources"][field] = source
                        elif (
                            field != "abstract" and previous and incoming and not already_source
                            and unicodedata.normalize("NFC", str(previous)).strip().casefold()
                            != unicodedata.normalize("NFC", str(incoming)).strip().casefold()
                        ):
                            chosen["metadata_disagreements"].append({
                                "field": field,
                                "chosen_source": chosen["metadata_field_sources"][field],
                                "chosen_value": previous,
                                "other_source": source,
                                "other_value": incoming,
                                "status": "REVIEW_REQUIRED_NOT_RESOLVED",
                            })
        return {"query": query, "checked_at": _utcnow(), "provider_status": provider_status,
                "papers": list(dedup.values()), "coverage": "NON_EXHAUSTIVE",
                "notice": "Search coverage and record freshness vary; absence is not proof of nonexistence."}

    async def paper(self, doi: str) -> dict:
        doi = normalize_doi(doi)
        try:
            record = (await self._get(CROSSREF, "/works/" + quote(doi, safe="")))["message"]
            if not isinstance(record, dict):
                raise TypeError("Crossref message was not an object")
            paper = _as_paper(record, "crossref")
            raw_fields = {"type": record.get("type"),
                          "relation": record.get("relation", {}),
                          "update_to": record.get("update-to", []),
                          "license": record.get("license", []),
                          "link": record.get("link", [])}
        except (KeyError, TypeError, AttributeError) as exc:
            raise ProviderError("Crossref returned a record without the expected metadata") from exc
        return {"checked_at": _utcnow(), "paper": paper, "raw_fields": raw_fields,
                "status": "METADATA_RETRIEVED_NOT_CONTENT_VERIFIED"}

    async def retraction(self, doi: str) -> dict:
        doi = normalize_doi(doi)
        try:
            item = (await self._get(CROSSREF, "/works/" + quote(doi, safe="")))["message"]
            if not isinstance(item, dict):
                raise TypeError("Crossref message was not an object")
            # Crossref stores each relation on one side only: a notice carries
            # "update-to" (this notice updates that work), while the updated work
            # carries "updated-by". Reading only "update-to" misses retractions of
            # the queried article entirely.
            updates = _update_rows(item.get("update-to"))
            updated_by = _update_rows(item.get("updated-by"))
        except ProviderError as exc:
            return {"doi": doi, "status": "NOT_VERIFIED", "error": str(exc),
                    "checked_at": _utcnow(), "provider": "crossref"}
        except (KeyError, TypeError, AttributeError):
            return {"doi": doi, "status": "NOT_VERIFIED",
                    "error": "Crossref returned a record without the expected metadata",
                    "checked_at": _utcnow(), "provider": "crossref"}
        retracted = any(x["type"] in RETR_TYPES for x in updated_by)
        notice = any(x["type"] in RETR_TYPES for x in updates)
        status = ("RETRACTION_REPORTED" if retracted else
                  "RETRACTION_NOTICE_REPORTED" if notice else
                  "UPDATE_REPORTED" if updates or updated_by else
                  "NO_UPDATE_IN_CHECKED_METADATA")
        return {"doi": doi, "status": status, "updates": updates,
                "updated_by": updated_by,
                "checked_at": _utcnow(), "provider": "crossref",
                "notice": "Absence in Crossref metadata does not establish that a paper is unretracted."}

    async def find_assets(self, doi: str) -> dict:
        metadata = await self.paper(doi)
        raw = metadata["raw_fields"]
        raw_links = raw.get("link")
        links = [{"url": x.get("URL"), "content_type": x.get("content-type")}
                 for x in (raw_links if isinstance(raw_links, list) else [])
                 if isinstance(x, dict) and x.get("URL")]
        raw_relations = raw.get("relation")
        relations = {k: v for k, v in (raw_relations.items() if isinstance(raw_relations, dict) else [])
                     if isinstance(k, str)
                     and any(term in k.lower() for term in ("dataset", "software", "supplement", "version"))}
        return {"doi": normalize_doi(doi), "status": "METADATA_ONLY",
                "links": links, "relations": relations,
                "notice": "Links are unverified publisher metadata and may require licensing/access."}

    async def fulltext(self, pmcid: str, max_chars: int = MAX_TEXT) -> dict:
        pmcid = pmcid.strip().upper()
        if not PMCID_RE.fullmatch(pmcid):
            raise ValueError("Expected PMCID such as PMC123456")
        max_chars = _limit(max_chars, MAX_TEXT)
        import defusedxml.ElementTree as ET  # only used when this optional route is requested
        raw = await self._get(EUROPE_PMC,
                              f"/europepmc/webservices/rest/{pmcid}/fullTextXML", xml=True)
        try:
            root = ET.fromstring(raw)
        except ET.ParseError as exc:
            raise ProviderError("Provider returned malformed full-text XML") from exc
        except RecursionError as exc:
            raise ProviderError("Provider returned excessively nested full-text XML") from exc
        # Bound nesting explicitly (iterative walk): provider documents
        # nest tens of levels, never thousands; deeper than this is abuse.
        depth_stack: list[tuple[Any, int]] = [(root, 1)]
        while depth_stack:
            node, depth = depth_stack.pop()
            if depth > 200:
                raise ProviderError("Provider returned excessively nested full-text XML")
            depth_stack.extend((child, depth + 1) for child in node)
        title = " ".join(root.findtext(".//article-title", default="").split())
        # Preserve a stable, source-addressable section/paragraph location for each quote.
        # JATS sections may nest. Iterate paragraphs once to prevent double counting.
        # Quotes may also live in abstracts, table cells and figure captions, so
        # scan those too; a <p> already emitted is never counted a second time.
        segments: list[dict[str, Any]] = []
        emitted: set[int] = set()

        def add_segment(text: str, section: str) -> None:
            text = " ".join(text.split())
            if not text:
                return
            index = len(segments) + 1
            segments.append({"span_id": f"{pmcid}:p{index}", "section": section,
                             "paragraph_index": index, "text": text,
                             "sha256_text": hashlib.sha256(text.encode()).hexdigest()})

        def float_label(element: Any, default: str) -> str:
            label = element.find("label")
            if label is not None:
                text = " ".join("".join(label.itertext()).split())
                if text:
                    return text
            return default

        def text_outside_paragraphs(element: Any) -> str:
            """Text of ``element`` with every ``<p>`` subtree removed.

            A paragraph nested inside a table cell is already emitted above as
            its own span; joining ``itertext()`` again would count the same
            passage twice, inflate ``paragraph_count`` and make one source
            location report two matches. Iterative: provider XML can nest
            thousands deep, where the recursive form raised RecursionError.
            """
            parts: list[str] = []
            stack: list[tuple[str, Any]] = [("elem", element)]
            while stack:
                kind, node = stack.pop()
                if kind == "text":
                    parts.append(node)
                    continue
                parts.append(node.text or "")
                for child in reversed(list(node)):
                    stack.append(("text", child.tail or ""))
                    if child.tag != "p":
                        stack.append(("elem", child))
            return "".join(parts)

        body = root.find(".//body")
        # Abstracts sit in front matter, outside <body>; scan them explicitly.
        for abstract in root.iter("abstract"):
            for paragraph in abstract.iter("p"):
                emitted.add(id(paragraph))
                add_segment("".join(paragraph.itertext()), "Abstract")
            direct_abstract = " ".join(text_outside_paragraphs(abstract).split())
            if direct_abstract:
                add_segment(direct_abstract, "Abstract")
        if body is not None:
            parents = {child: parent for parent in body.iter() for child in parent}
            for paragraph in body.iter("p"):
                if id(paragraph) in emitted:
                    continue
                paragraph_text = " ".join("".join(paragraph.itertext()).split())
                if not paragraph_text:
                    continue
                emitted.add(id(paragraph))
                # Walk the JATS tree using parent lookup; do not fabricate PDF page numbers.
                current = paragraph
                section = None
                while current in parents:
                    current = parents[current]
                    if current.tag == "sec":
                        section = current
                        break
                sec_title = (" ".join("".join(section.find("title").itertext()).split())
                             if section is not None and section.find("title") is not None
                             else "Unsectioned body")
                add_segment(paragraph_text, sec_title)
        # Table cell text is not inside <p>, and captions/footnotes can live
        # outside <body> (for example in back matter). Scan floats once each.
        for wrapper in root.iter("table-wrap"):
            label = float_label(wrapper, "Table")
            for paragraph in wrapper.iter("p"):
                if id(paragraph) not in emitted:
                    emitted.add(id(paragraph))
                    add_segment("".join(paragraph.itertext()), label)
            # Separate cells without splitting words around inline markup.
            add_segment(" ".join(text_outside_paragraphs(cell)
                                 for table in wrapper.iter("table")
                                 for cell in table.iter() if cell.tag in {"th", "td"}), label)
            caption = wrapper.find("caption")
            if caption is not None:
                caption_text = " ".join(text_outside_paragraphs(caption).split())
                if caption_text:
                    add_segment(caption_text, label)
        for figure in root.iter("fig"):
            label = float_label(figure, "Figure")
            for paragraph in figure.iter("p"):
                if id(paragraph) not in emitted:
                    emitted.add(id(paragraph))
                    add_segment("".join(paragraph.itertext()), label)
            caption = figure.find("caption")
            if caption is not None:
                caption_text = " ".join(text_outside_paragraphs(caption).split())
                if caption_text:
                    add_segment(caption_text, label)
        joined, spans = "", []
        for segment in segments:
            chunk = ("\n\n" if joined else "") + segment["section"] + ": " + segment["text"]
            if len(joined) + len(chunk) > max_chars:
                break
            begin = len(joined) + len("\n\n" if joined else "") + len(segment["section"]) + 2
            joined += chunk
            spans.append({**segment, "offset_start": begin,
                          "offset_end": begin + len(segment["text"])})
        return {"pmcid": pmcid, "title": title, "content": joined,
                "truncated": len(spans) != len(segments), "spans": spans,
                "paragraph_count": len(segments),
                "status": "FULLTEXT_ACCESSED_NOT_SCIENTIFICALLY_VERIFIED",
                "sha256_xml": hashlib.sha256(raw).hexdigest(), "checked_at": _utcnow(),
                "notice": "Each pN identifies a text passage in this retrieved XML only, not a PDF page."
                          " Source rights and scientific conclusions remain unverified."}

    async def source_quote(self, pmcid: str, quote_text: str,
                           max_chars: int = MAX_TEXT) -> dict:
        if not MIN_QUOTE <= len(quote_text.strip()) <= MAX_QUOTE:
            raise ValueError(
                f"Quote length must be {MIN_QUOTE}–{MAX_QUOTE} characters")
        full = await self.fulltext(pmcid, max_chars)
        matches = []
        for item in full["spans"]:
            span = _locate(item["text"], quote_text)
            if span is not None:
                matches.append({"span_id": item["span_id"], "section": item["section"],
                                "paragraph_index": item["paragraph_index"],
                                "sha256_text": item["sha256_text"], "text": item["text"],
                                "offset_start": span[0], "offset_end": span[1]})
        status = ("TEXTUAL_MATCH_ONLY" if matches else
                  "NOT_VERIFIED_SOURCE_TRUNCATED" if full["truncated"] else "NOT_VERIFIED")
        return {"pmcid": full["pmcid"], "quote": quote_text,
                "status": status,
                "matched_spans": matches, "xml_sha256": full["sha256_xml"],
                "retrieval_truncated": full["truncated"],
                "scientific_claim_verified": False,
                "notice": "Matching a direct source passage does not establish scientific validity."
                          " No match is inconclusive if retrieval was truncated."}


def verify_quote(quote_text: str, source_text: str, source_id: str) -> dict:
    """Verifies only literal textual presence; never scientific validity."""
    if not MIN_QUOTE <= len(quote_text.strip()) <= MAX_QUOTE:
        raise ValueError(f"Quote length must be {MIN_QUOTE}–{MAX_QUOTE} characters")
    if not (1 <= len(source_text) <= 250_000):
        raise ValueError("Source text length must be 1–250000 characters")
    if not (1 <= len(source_id.strip()) <= 300):
        raise ValueError("Source identifier required")
    span = _locate(source_text, quote_text)
    exact = span is not None
    return {"source_id": source_id, "quote": quote_text, "text_match": exact,
            "offset_start": span[0] if span else None,
            "offset_end": span[1] if span else None,
            "status": "TEXTUAL_MATCH_ONLY" if exact else "NOT_VERIFIED",
            "scientific_claim_verified": False,
            "source_text_sha256": hashlib.sha256(source_text.encode()).hexdigest(),
            "notice": "Text occurrence neither establishes causality nor replicates results."}


DESIGN_HINTS = {
    "randomization": [r"\brandomi[sz]ed\b", r"\brandom assignment\b"],
    "blinding": [r"\bdouble.blind\b", r"\bsingle.blind\b", r"\bblinded\b"],
    "power_analysis": [r"\bpower analysis\b", r"\bsample size calculation\b"],
    "preregistration": [r"\bpreregister", r"\bpre.register", r"\bregistered report\b"],
    "multiple_testing": [r"\bbonferroni\b", r"\bfalse discovery rate\b", r"\bfdr correction\b"],
    "confidence_intervals": [r"\bconfidence interval", r"\b95% ci\b"],
    "data_availability": [r"\bdata availability\b", r"\bdata are available\b"],
}


def screen_methodology(text: str, source_id: str) -> dict:
    if not 1 <= len(text) <= 250_000 or not source_id.strip():
        raise ValueError("Nonempty source text and source identifier are required")
    hits = {}
    for field, patterns in DESIGN_HINTS.items():
        found = []
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                found.append({"snippet": text[max(0, match.start() - 70):match.end() + 70],
                              "offset": match.start()})
        hits[field] = {"status": "TERM_MENTIONED" if found else "NOT_ASSESSED", "examples": found}
    return {"source_id": source_id, "status": "SCREENING_ONLY",
            "scientific_quality_assessed": False, "features": hits,
            "notice": "Keyword detection is not a valid risk-of-bias or methods-quality assessment."
                      " A non-match does not mean a method was not used."}


def compare_metadata(papers: list[dict]) -> dict:
    if not 2 <= len(papers) <= 20:
        raise ValueError("Provide between 2 and 20 papers")
    return {"status": "METADATA_COMPARISON_ONLY", "study_count": len(papers),
            "records": [{k: p.get(k) for k in ("doi", "title", "year", "source")}
                        for p in papers], "conflict_verdict": "NOT_VERIFIED",
            "notice": "A difference in metadata is not evidence of scientific contradiction."}


def evidence_graph(nodes: list[dict], edges: list[dict]) -> dict:
    if len(nodes) > 250 or len(edges) > 500:
        raise ValueError("Graph exceeds v0.1 safety limits")
    ids = [n.get("id") for n in nodes]
    if any(not isinstance(n, str) or not n.strip() for n in ids) or len(ids) != len(set(ids)):
        raise ValueError("Node IDs must be unique nonempty strings")
    for e in edges:
        if e.get("source") not in ids or e.get("target") not in ids:
            raise ValueError("Edges must reference existing nodes")
        if not e.get("evidence_id"):
            raise ValueError("Edges need explicit evidence_id; never infer links")
    return {"nodes": nodes, "edges": edges, "status": "USER_SUPPLIED_EDGES_UNVERIFIED",
            "notice": "Edges are stored as assertions, not independently verified scientific facts."}


class EvidenceLedger:
    """Append-only hash-chained JSONL; no tamper-proof claims against file replacement."""

    def __init__(self, file: str | Path | None = None):
        self.file = Path(file or os.getenv("EVIDENCE_LEDGER_PATH") or "evidence-ledger.jsonl")
        self._lock_path = str(self.file) + ".lock"
        # (ino, size, mtime_ns, count, head) of the last verified tail state;
        # a stat match proves the file is unchanged since verification.
        self._tail_cache: tuple[int, int, int, int, str] | None = None

    @staticmethod
    def _hash(entry: dict) -> str:
        # Canonicalize through a JSON round-trip first: int dict keys become
        # strings (as they are in the file), so append-time and verify-time
        # hashes sort identically. Without this, {2: .., 10: ..} hashed in
        # numeric order at append and lexicographic order at verify, and
        # the ledger declared its own record tampered (then refused every
        # later append). Mixed-type keys also stop raising TypeError here.
        canonical = json.loads(json.dumps(entry, ensure_ascii=False, allow_nan=False))
        data = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(data.encode()).hexdigest()

    @staticmethod
    def _hash_parsed(entry: dict) -> str:
        # Fast path for records that came from _strict_json_loads: every key
        # at every level is already a string, so the JSON round-trip in
        # _hash is the identity and the canonical dumps alone is the hash
        # input _hash would compute. The append path keeps _hash because
        # its raw entries may still carry int dict keys.
        data = json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        return hashlib.sha256(data.encode()).hexdigest()

    def verify(self) -> dict:
        # Reading while another process appends could observe a partial line.
        # The append path already holds this lock; only a reader needs to take
        # it, and an absent ledger needs no lock at all.
        if not self.file.exists():
            return {"status": "VALID_EMPTY", "count": 0, "head": "0" * 64}
        with FileLock(self._lock_path, timeout=15):
            return self._verify_locked()

    def _verify_locked(self) -> dict:
        prev, count = "0" * 64, 0
        if not self.file.exists():
            return {"status": "VALID_EMPTY", "count": 0, "head": prev}
        try:
            with self.file.open(encoding="utf-8") as file:
                for line in file:
                    record = _strict_json_loads(line)
                    digest = record.pop("entry_hash")
                    if record.get("previous_hash") != prev or self._hash_parsed(record) != digest:
                        return {"status": "TAMPER_DETECTED", "line": count + 1}
                    prev, count = digest, count + 1
        except (OSError, ValueError, KeyError, TypeError, AttributeError,
                RecursionError):
            return {"status": "TAMPER_OR_CORRUPTION_DETECTED", "line": count + 1}
        return {"status": "VALID", "count": count, "head": prev}

    def _read_tail_and_count(self) -> tuple[list[str], int]:
        """Return (last two lines, total line count) reading backwards.

        Only the newest records are ever parsed; the rest of the file is
        scanned in chunks counting newlines (C-speed) instead of decoding
        and discarding every line in Python.
        """
        size = self.file.stat().st_size
        if not size:
            return [], 0
        buffer = b""
        newlines = 0
        pos = size
        prefix_newlines = 0
        with self.file.open("rb") as fh:
            while pos > 0 and newlines < 3:
                step = min(pos, 65536)
                pos -= step
                fh.seek(pos)
                chunk = fh.read(step)
                buffer = chunk + buffer
                newlines += chunk.count(b"\n")
            while pos > 0:
                step = min(pos, 65536)
                pos -= step
                fh.seek(pos)
                prefix_newlines += fh.read(step).count(b"\n")
        total_newlines = prefix_newlines + newlines
        count = total_newlines if buffer.endswith(b"\n") else total_newlines + 1
        return buffer.decode("utf-8").splitlines()[-2:], count

    def _remember_tail(self, count: int, head: str) -> None:
        try:
            written = self.file.stat()
            self._tail_cache = (written.st_ino, written.st_size, written.st_mtime_ns, count, head)
        except OSError:
            self._tail_cache = None

    def _tail_state_locked(self) -> dict:
        """Verify only the newest chain link instead of re-hashing every entry.

        Appending needs a trustworthy head and count, not a full audit: the
        newest record must hash correctly and chain to its predecessor (or to
        the genesis zero hash), and the predecessor must hash correctly too.
        Older links are audited by verify(), which still re-hashes the whole
        chain. Anything else fails closed. This keeps append O(1) in hashing
        work instead of re-verifying the full chain on every write.
        """
        prev, count = "0" * 64, 0
        if not self.file.exists():
            return {"status": "VALID_EMPTY", "count": 0, "head": prev}
        if not self.file.is_file():
            return {"status": "TAMPER_OR_CORRUPTION_DETECTED", "line": 0}
        try:
            stat = self.file.stat()
        except OSError:
            return {"status": "TAMPER_OR_CORRUPTION_DETECTED", "line": 0}
        cache = self._tail_cache
        if (
            cache is not None
            and cache[0] == stat.st_ino
            and cache[1] == stat.st_size
            and cache[2] == stat.st_mtime_ns
        ):
            return {
                "status": "VALID" if cache[3] else "VALID_EMPTY",
                "count": cache[3],
                "head": cache[4],
            }
        tail: list[str] = []
        try:
            tail, count = self._read_tail_and_count()
            if tail:
                record = _strict_json_loads(tail[-1])
                digest = record.pop("entry_hash")
                if self._hash_parsed(record) != digest:
                    return {"status": "TAMPER_DETECTED", "line": count}
                expected = prev
                if len(tail) == 2:
                    predecessor = _strict_json_loads(tail[0])
                    predecessor_digest = predecessor.pop("entry_hash")
                    if self._hash_parsed(predecessor) != predecessor_digest:
                        return {"status": "TAMPER_DETECTED", "line": count - 1}
                    expected = predecessor_digest
                if record.get("previous_hash") != expected:
                    return {"status": "TAMPER_DETECTED", "line": count}
                prev = digest
        except (OSError, ValueError, KeyError, TypeError, AttributeError,
                RecursionError):
            return {"status": "TAMPER_OR_CORRUPTION_DETECTED", "line": count}
        if count:
            self._remember_tail(count, prev)
        return {"status": "VALID" if count else "VALID_EMPTY", "count": count, "head": prev}

    async def append(self, kind: str, payload: dict) -> dict:
        if not isinstance(kind, str) or not re.fullmatch(r"[a-z_]{2,48}", kind):
            raise ValueError("Invalid evidence type")
        if not isinstance(payload, dict):
            # Callers rely on ValueError for every rejected append.
            raise ValueError("Evidence payload must be an object")  # noqa: TRY004
        try:
            encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        except RecursionError as exc:
            raise ValueError("Evidence payload exceeds supported nesting depth") from exc
        if len(encoded.encode()) > 100_000:
            raise ValueError("Evidence payload exceeds limit")
        return await asyncio.to_thread(self._append_locked, kind, payload)

    def _truncate_torn_tail(self) -> None:
        """Drop an unterminated final partial line left by a crashed append.

        Only a tail with no trailing newline is truncated: that is the
        signature of a write interrupted mid-line (the entry never
        committed). A newline-terminated corrupt line is tampering and
        stays refused by the tail check below.
        """
        if not self.file.is_file():
            return
        size = self.file.stat().st_size
        if not size:
            return
        with self.file.open("r+b") as fh:
            fh.seek(size - 1)
            if fh.read(1) == b"\n":
                return
            fh.seek(0, os.SEEK_END)
            pos = fh.tell()
            while pos > 0:
                step = min(pos, 65536)
                pos -= step
                fh.seek(pos)
                chunk = fh.read(step)
                idx = chunk.rfind(b"\n")
                if idx != -1:
                    fh.truncate(pos + idx + 1)
                    fh.flush()
                    os.fsync(fh.fileno())
                    return
            fh.truncate(0)
            fh.flush()
            os.fsync(fh.fileno())

    def _append_locked(self, kind: str, payload: dict) -> dict:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        # FileLock synchronizes independent tool calls, processes and server instances.
        with FileLock(self._lock_path, timeout=15):
            self._truncate_torn_tail()
            check = self._tail_state_locked()
            if check["status"] not in ("VALID", "VALID_EMPTY"):
                raise ValueError("Refusing to append to corrupt ledger")
            entry = {"schema": "evidence-ledger-v1", "kind": kind,
                     "timestamp": _utcnow(), "previous_hash": check["head"], "payload": payload}
            try:
                entry["entry_hash"] = self._hash(entry)
            except RecursionError as exc:
                raise ValueError(
                    "Evidence payload exceeds supported nesting depth") from exc
            # Write the canonical (round-tripped) form: sort_keys on the
            # raw entry raises TypeError for mixed int/str payload keys.
            canonical = json.loads(json.dumps(entry, ensure_ascii=False, allow_nan=False))
            with self.file.open("a", encoding="utf-8") as file:
                file.write(json.dumps(canonical, sort_keys=True, ensure_ascii=False) + "\n")
                file.flush()
                os.fsync(file.fileno())
            self._remember_tail(check["count"] + 1, entry["entry_hash"])
            return {"status": "RECORDED", "hash": entry["entry_hash"],
                    "entry_number": check["count"] + 1, "path": str(self.file)}
