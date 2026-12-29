"""Surgical add-ons for strict grounding, eval metrics, and CLI/CI alignment."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from waterfall_agent.models import ClauseCitation, DocumentChunk
from waterfall_agent.rag import detect_prompt_injection


def _pct_to_bps_set(text: str) -> set[Decimal]:
    out: set[Decimal] = set()
    for m in re.finditer(r"(?<!\d)(\d+(?:\.\d+)?)\s*%", text or ""):
        out.add(Decimal(m.group(1)) * Decimal(100))
    return out


def _pct_to_bps_values(text: str) -> list[Decimal]:
    out: list[Decimal] = []
    for m in re.finditer(r"(?<!\d)(\d+(?:\.\d+)?)\s*%", text or ""):
        out.append(Decimal(m.group(1)) * Decimal(100))
    return out


@dataclass(frozen=True)
class EvalReport:
    total_cases: int
    matched_cases: int
    precision: float
    recall: float
    f1: float
    false_positives: list[str]
    false_negatives: list[str]


_BPS_RE = re.compile(
    r"(?<!\d)(\d+(?:\.\d+)?)\s*(?:bps|basis\s+points?)\b", re.IGNORECASE
)
_PCT_RE = re.compile(r"(?<!\d)(\d+(?:\.\d+)?)\s*(?:%|percent)\b", re.IGNORECASE)
_SECTION_RE = re.compile(
    r"\b(?:section|sec\.?|article|art\.?|clause)\s+\d+(?:\.\d+)*\b", re.IGNORECASE
)


def _strip_section_refs(text: str) -> str:
    return _SECTION_RE.sub(" ", text)


def extract_bps_values(text: str) -> set[Decimal]:
    cleaned = _strip_section_refs(text)
    values: set[Decimal] = set()
    for match in _BPS_RE.finditer(cleaned):
        try:
            values.add(Decimal(match.group(1)))
        except InvalidOperation:
            continue
    return values


def extract_pct_values(text: str) -> set[Decimal]:
    cleaned = _strip_section_refs(text)
    values: set[Decimal] = set()
    for match in _PCT_RE.finditer(cleaned):
        try:
            values.add(Decimal(match.group(1)))
        except InvalidOperation:
            continue
    return values


_FEE_PCT_BPS_RE = re.compile(
    r"(?<!\d)(\d+(?:\.\d+)?)\s*%\s*(?:(?:management|mgmt|base)?\s*fee\s*)?(?:discount|rebate|offset|waiver)",
    re.IGNORECASE,
)


def _fee_pct_to_bps_set(text: str) -> set[Decimal]:
    out: set[Decimal] = set()
    for m in _FEE_PCT_BPS_RE.finditer(text or ""):
        out.add(Decimal(m.group(1)) * Decimal(100))
    return out


def verify_citation_strict(
    citation: ClauseCitation,
    chunks: Iterable[DocumentChunk],
) -> tuple[bool, str]:
    """Strict, non-bypassable grounding verifier.

    Prevents:
    - Prompt injection in rule or quote
    - Cross-value bps/percent collisions ("5 bps" vs "50 bps", "25 bps" vs "Section 25")
    - Missing or mismatched chunk_hash / quote_span
    - Silent pass-through when no matching source chunk exists
    """
    chunk_list = list(chunks)
    if not chunk_list:
        return False, "NO_SOURCE_CHUNKS"

    if detect_prompt_injection(citation.extracted_rule) or (
        citation.quote_span and detect_prompt_injection(citation.quote_span)
    ):
        return False, "PROMPT_INJECTION_DETECTED"

    doc_chunks = [c for c in chunk_list if c.doc_ref == citation.doc_ref]
    if not doc_chunks:
        return False, f"DOC_REF_NOT_FOUND:{citation.doc_ref}"

    if citation.page_num is not None:
        doc_chunks = [c for c in doc_chunks if c.page_num == citation.page_num]
        if not doc_chunks:
            return False, f"PAGE_MISMATCH:{citation.doc_ref}:p{citation.page_num}"

    if citation.chunk_hash:
        doc_chunks = [c for c in doc_chunks if c.chunk_hash == citation.chunk_hash]
        if not doc_chunks:
            return False, f"CHUNK_HASH_MISMATCH:{citation.chunk_hash}"

    if not citation.quote_span or not citation.quote_span.strip():
        return False, "MISSING_QUOTE_SPAN"

    span = citation.quote_span.strip()
    matched_chunks = [c for c in doc_chunks if span in c.text]
    if not matched_chunks:
        return False, "QUOTE_SPAN_NOT_IN_CHUNK"

    source_text = " ".join(c.text for c in matched_chunks)
    rule_bps = extract_bps_values(citation.extracted_rule)
    source_bps = set(extract_bps_values(source_text)) | _fee_pct_to_bps_set(source_text)
    if rule_bps and not rule_bps.issubset(source_bps):
        return False, f"BPS_MISMATCH:{sorted(rule_bps)}:source={sorted(source_bps)}"

    rule_pct = extract_pct_values(citation.extracted_rule)
    source_pct = extract_pct_values(source_text)
    if rule_pct and not rule_pct.issubset(source_pct):
        return (
            False,
            f"PCT_MISMATCH:rule={sorted(rule_pct)}:source={sorted(source_pct)}",
        )

    if citation.fee_discount_bps is not None:
        expected_bps = Decimal(citation.fee_discount_bps)
        if expected_bps not in source_bps:
            return False, f"FEE_DISCOUNT_BPS_MISMATCH:{expected_bps}"

    return True, "VERIFIED_STRICT"


def compute_extraction_metrics(
    expected_ids: set[str],
    predicted_ids: set[str],
    verified_ids: set[str] | None = None,
) -> EvalReport:
    active_preds = (
        predicted_ids if verified_ids is None else (predicted_ids & verified_ids)
    )
    tp = sorted(expected_ids & active_preds)
    fp = sorted(active_preds - expected_ids)
    fn = sorted(expected_ids - active_preds)

    precision = len(tp) / len(active_preds) if active_preds else 0.0
    recall = len(tp) / len(expected_ids) if expected_ids else 1.0
    f1 = (
        (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    )
    return EvalReport(
        total_cases=len(expected_ids),
        matched_cases=len(tp),
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1=round(f1, 4),
        false_positives=fp,
        false_negatives=fn,
    )
