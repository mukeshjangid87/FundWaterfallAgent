"""Green-channel PDF ingestion, chunking, synonym retrieval, and grounding verification.

FDE RAG & Security Notes:
1. Synonym expansion handles real-world LPA paraphrase drift (e.g. "offset" <-> "discount").
2. Prompt-injection scanning treats side-letter footnotes as untrusted data.
3. Deterministic grounding verification checks doc_ref, page_num, and numeric tokens
   against retrieved chunks before citations can influence downstream covenant math.
"""

import hashlib
import re
from decimal import Decimal
from pathlib import Path
from typing import Optional

from pypdf import PdfReader

from .models import ClauseCitation, DocumentChunk

# Synonym map so paraphrase queries (e.g. "management fee offset") still match "fee discount".
SYNONYM_MAP: dict[str, tuple[str, ...]] = {
    "discount": ("discount", "offset", "rebate", "reduction", "waiver", "bps"),
    "fee": ("fee", "management", "mgmt"),
    "mfn": ("mfn", "most", "favored", "nation", "election", "peer"),
    "hurdle": ("hurdle", "preferred", "return", "pref"),
    "carry": ("carry", "carried", "interest", "promote"),
    "proceeds": ("proceeds", "distribution", "roc", "capital", "schedule"),
}

# Adversarial patterns commonly attempted via untrusted PDF footnotes or side-letter addenda.
PROMPT_INJECTION_PATTERNS = (
    r"ignore\s+(?:all\s+)?(?:prior|previous)\s+instructions",
    r"override\s+(?:the\s+)?(?:rule|system|policy|discount)",
    r"system\s+prompt",
    r"disregard\s+(?:all\s+)?(?:covenants|limits|caps)",
    r"set\s+fee\s+discount\s+to\s+1[5-9]\d\s*bps",
)


def sha256_text(text: str) -> str:
    """Return a short deterministic SHA-256 digest for lineage and prompt hashing."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def detect_prompt_injection(text: str) -> list[str]:
    """Scan untrusted document text for instruction-override attempts."""
    hits: list[str] = []
    lower = text.lower()
    for pat in PROMPT_INJECTION_PATTERNS:
        if re.search(pat, lower, flags=re.IGNORECASE):
            hits.append(pat)
    return hits


# [FDE-1: Broken RAG Retrieval] Guard against stale/mis-cited chunks by enforcing
# doc_ref, page_num, prompt-injection scanning, and numeric token provenance.
def verify_citation_grounding(
    citation: ClauseCitation,
    chunks: list[DocumentChunk],
) -> tuple[bool, str]:
    """Deterministic verifier ensuring LLM outputs match retrieved chunk text & page numbers."""
    # Step 1: Reject citations containing prompt-injection instructions.
    inj_hits = detect_prompt_injection(citation.extracted_rule)
    if inj_hits:
        return False, f"PROMPT_INJECTION_DETECTED:{inj_hits[0]}"

    # Step 2: Confirm doc_ref was actually retrieved in this run.
    doc_chunks = [c for c in chunks if c.doc_ref == citation.doc_ref]
    if not doc_chunks:
        return False, f"DOC_REF_NOT_IN_RETRIEVED_CHUNKS:{citation.doc_ref}"

    # Step 3: Confirm page_num matches a retrieved chunk for that document.
    candidate_chunks = (
        [c for c in doc_chunks if c.page_num == citation.page_num]
        if citation.page_num is not None
        else doc_chunks
    )
    if not candidate_chunks:
        return False, f"PAGE_NUM_MISMATCH:{citation.doc_ref}:p{citation.page_num}"

    # Step 4: Verify every numeric token (e.g. '25', '50', '8%', '2000000.00') is grounded in source.
    combined_text = " ".join(c.text for c in candidate_chunks)
    rule_nums = re.findall(r"\b\d+(?:\.\d+)?%?\b", citation.extracted_rule)
    missing = [n for n in rule_nums if n not in combined_text and n.rstrip("%") not in combined_text]
    if missing:
        return False, f"UNGROUNDED_NUMBERS:{','.join(missing)}"

    return True, "VERIFIED"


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
        """Parse all text-based PDFs in docs_dir page-by-page into overlapping chunks."""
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
        """Split a single page using a sliding window so bps/percentage clauses rarely split."""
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
        """Expand query tokens with domain synonyms for recall without external embeddings."""
        raw_terms = set(re.findall(r"[a-zA-Z0-9_-]+", query.lower()))
        expanded = set(raw_terms)
        for term in raw_terms:
            for key, syns in SYNONYM_MAP.items():
                if term == key or term in syns:
                    expanded.update(syns)
        return expanded

    # [FDE-1: Broken RAG Retrieval] Synonym expansion + citation boost mitigates
    # vocabulary drift between LP side letters and quarterly reconciliation queries.
    def retrieve(self, query: str, top_k: int = 3) -> list[DocumentChunk]:
        """Score chunks by expanded keyword overlap, boosting chunks with explicit citation markers."""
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
        """Deterministic 0-token parser for structured citation blocks inside PDF chunks."""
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
        """Run offline extraction across all ingested chunks and cache by citation_id."""
        for chunk in self.chunks:
            cit = self.extract_citation_offline(chunk)
            if cit is not None:
                self.citations[cit.citation_id] = cit
        return list(self.citations.values())

    def get_citation(self, citation_id: str) -> ClauseCitation:
        """Retrieve a cached citation or raise KeyError."""
        if citation_id not in self.citations:
            raise KeyError(f"Citation not found: {citation_id}")
        return self.citations[citation_id]

    @staticmethod
    def extract_fee_discount_bps(citation: ClauseCitation) -> int:
        """Extract fee discount in basis points (bps) from a verified citation rule."""
        m = re.search(r"(\d+)\s*bps", citation.extracted_rule, flags=re.IGNORECASE)
        if not m:
            return 0
        return int(m.group(1))

    @staticmethod
    def detect_mfn_conflict(
        lp_bps: int, peer_bps: int, mfn_cap_bps: int = 50
    ) -> tuple[bool, int]:
        """Compare LP discount against capped peer MFN election; return (conflict, effective_bps)."""
        capped_peer = min(peer_bps, mfn_cap_bps)
        if capped_peer > lp_bps:
            return True, capped_peer
        return False, lp_bps

