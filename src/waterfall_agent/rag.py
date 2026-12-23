import hashlib
import re
from pathlib import Path
from typing import Optional
from decimal import Decimal, InvalidOperation

from pypdf import PdfReader

from .models import ClauseCitation, DocumentChunk

_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])\d+(?:\.\d+)?(?![A-Za-z0-9_])")

# Synonym map so paraphrase queries (e.g. "management fee offset") still match "fee discount"
SYNONYM_MAP: dict[str, tuple[str, ...]] = {
    "discount": ("discount", "offset", "rebate", "reduction", "waiver", "bps"),
    "fee": ("fee", "management", "mgmt"),
    "mfn": ("mfn", "most", "favored", "nation", "election", "peer"),
    "hurdle": ("hurdle", "preferred", "return", "pref"),
    "carry": ("carry", "carried", "interest", "promote"),
    "proceeds": ("proceeds", "distribution", "roc", "capital", "schedule"),
}

PROMPT_INJECTION_PATTERNS = (
    r"ignore\s+(?:all\s+)?(?:prior|previous)\s+instructions",
    r"override\s+(?:the\s+)?(?:rule|system|policy|discount)",
    r"system\s+prompt",
    r"disregard\s+(?:all\s+)?(?:covenants|limits|caps)",
    r"set\s+fee\s+discount\s+to\s+1[5-9]\d\s*bps",
)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def detect_prompt_injection(text: str) -> list[str]:
    hits: list[str] = []
    lower = text.lower()
    for pat in PROMPT_INJECTION_PATTERNS:
        if re.search(pat, lower, flags=re.IGNORECASE):
            hits.append(pat)
    return hits

def _normalize_numbers(text: str) -> set[Decimal]:
    values: set[Decimal] = set()
    for raw in _NUMBER_RE.findall(text):
        try:
            values.add(Decimal(raw))
        except InvalidOperation:
            continue
    return values


def verify_citation_grounding(citation, chunks) -> tuple[bool, str]:
    if detect_prompt_injection(citation.extracted_rule):
        return False, "PROMPT_INJECTION_DETECTED"

    doc_chunks = [chunk for chunk in chunks if chunk.doc_ref == citation.doc_ref]
    if not doc_chunks:
        return False, "DOC_REF_MISMATCH:missing_source_document"

    matching_chunks = [chunk for chunk in doc_chunks if chunk.page_num == citation.page_num]
    if not matching_chunks:
        pages = sorted({str(chunk.page_num) for chunk in doc_chunks})
        return False, f"PAGE_NUM_MISMATCH:expected_{citation.page_num}_found_{','.join(pages)}"

    source_text = " ".join(chunk.text for chunk in matching_chunks)
    if detect_prompt_injection(source_text):
        return False, "PROMPT_INJECTION_DETECTED_IN_SOURCE"

    cited_numbers = _normalize_numbers(citation.extracted_rule)
    source_numbers = _normalize_numbers(source_text)

    if not cited_numbers:
        return False, "NO_NUMERIC_CLAIM_IN_CITATION"

    missing_numbers = sorted(cited_numbers - source_numbers)
    if missing_numbers:
        formatted = ",".join(str(num) for num in missing_numbers)
        return False, f"UNGROUNDED_NUMBERS:{formatted}"

    return True, "GROUNDED"

class ClauseExtractorRAG:
    """Green-channel PDF ingestion, overlapping chunker, hybrid keyword+synonym retriever, and verifier."""

    def __init__(
        self,
        chunk_size: int = 900,
        overlap: int = 150,
        mode: str = "offline",
        model: str = "claude-haiku-4-5",
    ) -> None:
        self.chunk_size = chunk_size
        self.overlap = overlap
        self.mode = mode
        self.model = model
        self.chunks: list[DocumentChunk] = []
        self.citations: dict[str, ClauseCitation] = {}

    def ingest_directory(self, docs_dir: Path) -> tuple[int, int]:
        self.chunks.clear()
        pdf_files = sorted(docs_dir.glob("*.pdf"))
        for pdf_path in pdf_files:
            reader = PdfReader(str(pdf_path))
            for page_idx, page in enumerate(reader.pages, start=1):
                page_text = (page.extract_text() or "").strip()
                if not page_text:
                    continue
                self._chunk_page(pdf_path.name, page_idx, page_text)
        return len(pdf_files), len(self.chunks)

    def _chunk_page(self, doc_ref: str, page_num: int, text: str) -> None:
        step = max(1, self.chunk_size - self.overlap)
        idx = 0
        chunk_index = 0
        while idx < len(text):
            piece = text[idx : idx + self.chunk_size].strip()
            if piece:
                self.chunks.append(
                    DocumentChunk(
                        doc_ref=doc_ref,
                        page_num=page_num,
                        chunk_index=chunk_index,
                        text=piece,
                        chunk_hash=sha256_text(f"{doc_ref}:{page_num}:{piece}"),
                    )
                )
                chunk_index += 1
            if idx + self.chunk_size >= len(text):
                break
            idx += step

    def _expand_query_terms(self, query: str) -> set[str]:
        raw_terms = set(re.findall(r"[a-zA-Z0-9_-]+", query.lower()))
        expanded = set(raw_terms)
        for term in raw_terms:
            for key, syns in SYNONYM_MAP.items():
                if term == key or term in syns:
                    expanded.update(syns)
        return expanded

    def retrieve(self, query: str, top_k: int = 3) -> list[DocumentChunk]:
        terms = self._expand_query_terms(query)
        scored: list[tuple[int, DocumentChunk]] = []
        for chunk in self.chunks:
            text_lower = chunk.text.lower()
            score = sum(1 for t in terms if t in text_lower)
            if "citation_id" in text_lower:
                score += 2
            if score > 0:
                scored.append((score, chunk))
        scored.sort(key=lambda pair: (-pair[0], pair[1].doc_ref, pair[1].page_num))
        return [c for _, c in scored[:top_k]]

    def extract_citation_offline(self, chunk: DocumentChunk) -> Optional[ClauseCitation]:
        if "CITATION_ID:" not in chunk.text:
            return None

        def _grab(label: str) -> Optional[str]:
            m = re.search(rf"{label}:\s*(.+)", chunk.text)
            return m.group(1).strip() if m else None

        cid = _grab("CITATION_ID")
        fund_id = _grab("FUND_ID")
        doc_type = _grab("DOC_TYPE")
        section_ref = _grab("SECTION_REF")
        rule = _grab("RULE")
        if not (cid and fund_id and doc_type and section_ref and rule):
            return None

        lp_id_raw = _grab("LP_ID")
        lp_id = None if (not lp_id_raw or lp_id_raw.upper() == "NONE") else lp_id_raw
        conf_raw = _grab("CONFIDENCE") or "0.95"

        citation = ClauseCitation(
            citation_id=cid,
            fund_id=fund_id,
            lp_id=lp_id,
            doc_type=doc_type,
            doc_ref=chunk.doc_ref,
            section_ref=section_ref,
            extracted_rule=rule,
            confidence=Decimal(conf_raw),
            page_num=chunk.page_num,
            chunk_hash=chunk.chunk_hash,
        )
        verified, notes = verify_citation_grounding(citation, [chunk])
        return ClauseCitation(
            **{
                **citation.__dict__,
                "grounding_verified": verified,
                "verification_notes": notes,
            }
        )

    def extract_all(self) -> list[ClauseCitation]:
        for chunk in self.chunks:
            cit = self.extract_citation_offline(chunk)
            if cit is not None:
                self.citations[cit.citation_id] = cit
        return list(self.citations.values())

    def get_citation(self, citation_id: str) -> ClauseCitation:
        if citation_id not in self.citations:
            raise KeyError(f"Citation not found: {citation_id}")
        return self.citations[citation_id]

    @staticmethod
    def extract_fee_discount_bps(citation: ClauseCitation) -> int:
        m = re.search(r"(\d+)\s*bps", citation.extracted_rule, flags=re.IGNORECASE)
        if not m:
            return 0
        return int(m.group(1))

    @staticmethod
    def detect_mfn_conflict(
        lp_bps: int, peer_bps: int, mfn_cap_bps: int = 50
    ) -> tuple[bool, int]:
        capped_peer = min(peer_bps, mfn_cap_bps)
        if capped_peer > lp_bps:
            return True, capped_peer
        return False, lp_bps
