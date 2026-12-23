from dataclasses import dataclass
from decimal import Decimal
import json
import os
from pathlib import Path
import re
from .models import ClauseCitation


@dataclass(frozen=True)
class DocumentChunk:
    doc_ref: str
    page_num: int
    chunk_index: int
    text: str


class ClauseExtractorRAG:
    """Read-only Green-channel PDF chunker, retriever, and dual offline/LLM extractor."""

    _DISCOUNT_RE = re.compile(r"(\d+)\s*bps", re.IGNORECASE)
    _PIPE_FIELD_RE = re.compile(r"([A-Z_]+):\s*([^|]+)")

    def __init__(
        self,
        chunk_size: int = 900,
        overlap: int = 150,
        mode: str = "offline",
        model: str | None = None,
    ) -> None:
        if mode not in ("offline", "llm"):
            raise ValueError("mode must be 'offline' or 'llm'.")
        self.chunk_size = chunk_size
        self.overlap = overlap
        self.mode = mode
        self.model = model or os.getenv("CLAUDE_MODEL", "claude-haiku-4-5")
        self.chunks: list[DocumentChunk] = []
        self.citations: dict[str, ClauseCitation] = {}

    def _chunk_text(self, text: str) -> list[str]:
        cleaned = " ".join(text.split())
        if not cleaned:
            return []
        if len(cleaned) <= self.chunk_size:
            return [cleaned]
        out: list[str] = []
        step = max(1, self.chunk_size - self.overlap)
        start = 0
        while start < len(cleaned):
            out.append(cleaned[start : start + self.chunk_size])
            if start + self.chunk_size >= len(cleaned):
                break
            start += step
        return out

    def ingest_pdf(self, path: Path) -> list[DocumentChunk]:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        doc_chunks: list[DocumentChunk] = []
        for page_idx, page in enumerate(reader.pages, start=1):
            raw = page.extract_text() or ""
            for c_idx, chunk_text in enumerate(self._chunk_text(raw)):
                chunk = DocumentChunk(
                    doc_ref=path.name,
                    page_num=page_idx,
                    chunk_index=c_idx,
                    text=chunk_text,
                )
                doc_chunks.append(chunk)
                self.chunks.append(chunk)
        return doc_chunks

    def ingest_directory(self, directory: Path) -> tuple[int, int]:
        if not directory.exists():
            raise FileNotFoundError(f"Docs directory not found: {directory}")
        pdfs = sorted(directory.glob("*.pdf"))
        for pdf_path in pdfs:
            self.ingest_pdf(pdf_path)
        return len(pdfs), len(self.chunks)

    def retrieve(self, query: str, top_k: int = 3) -> list[DocumentChunk]:
        terms = [t.lower() for t in re.findall(r"[a-zA-Z0-9_]+", query) if len(t) > 2]
        scored: list[tuple[int, DocumentChunk]] = []
        for chunk in self.chunks:
            low = chunk.text.lower()
            score = sum(low.count(term) for term in terms)
            if score > 0:
                scored.append((score, chunk))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [c for _, c in scored[:top_k]]

    def extract_citation_offline(self, chunk: DocumentChunk) -> ClauseCitation | None:
        if "CITATION_ID:" not in chunk.text:
            return None
        start = chunk.text.find("CITATION_ID:")
        snippet = chunk.text[start:]
        kv: dict[str, str] = {}
        for match in self._PIPE_FIELD_RE.finditer(snippet):
            kv[match.group(1).strip()] = match.group(2).strip()
        required = ("CITATION_ID", "FUND_ID", "DOC_TYPE", "SECTION_REF", "CONFIDENCE", "RULE")
        if not all(k in kv for k in required):
            return None
        lp_raw = kv.get("LP_ID", "")
        lp_id = None if lp_raw in ("", "ALL", "NONE") else lp_raw
        return ClauseCitation(
            citation_id=kv["CITATION_ID"],
            fund_id=kv["FUND_ID"],
            lp_id=lp_id,
            doc_type=kv["DOC_TYPE"],
            doc_ref=chunk.doc_ref,
            section_ref=kv["SECTION_REF"],
            extracted_rule=kv["RULE"],
            confidence=Decimal(kv["CONFIDENCE"]),
            page_num=chunk.page_num,
        )

    def extract_citation_llm(self, query: str, chunks: list[DocumentChunk]) -> list[ClauseCitation]:
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is required when running with --mode llm.")
        try:
            import anthropic
        except ImportError as exc:
            raise RuntimeError("Install optional dependency with: pip install -e '.[llm]'") from exc

        context = "\n\n".join(
            f"[DOC={c.doc_ref} PAGE={c.page_num}]\n{c.text}" for c in chunks
        )
        prompt = (
            "Extract grounded fund covenant citations as a strict JSON array. "
            "Each item must have keys: citation_id, fund_id, lp_id (string or null), "
            "doc_type, doc_ref, section_ref, extracted_rule, confidence (number), page_num (int). "
            f"Query: {query}\n\nPassages:\n{context}"
        )
        client = anthropic.Anthropic(api_key=api_key)
        resp = client.messages.create(
            model=self.model,
            max_tokens=800,
            messages=[{"role": "user", "content": prompt}],
        )
        raw_text = resp.content[0].text.strip()
        if raw_text.startswith("```"):
            raw_text = re.sub(r"^```(?:json)?|```$", "", raw_text, flags=re.MULTILINE).strip()
        items = json.loads(raw_text)
        extracted: list[ClauseCitation] = []
        for item in items:
            cit = ClauseCitation(
                citation_id=item["citation_id"],
                fund_id=item["fund_id"],
                lp_id=item.get("lp_id"),
                doc_type=item["doc_type"],
                doc_ref=item["doc_ref"],
                section_ref=item["section_ref"],
                extracted_rule=item["extracted_rule"],
                confidence=Decimal(str(item["confidence"])),
                page_num=item.get("page_num"),
            )
            extracted.append(cit)
        return extracted

    def extract_all(self, query: str = "CITATION_ID hurdle carry fee discount MFN proceeds") -> list[ClauseCitation]:
        if self.mode == "llm":
            top_chunks = self.retrieve(query, top_k=6)
            for cit in self.extract_citation_llm(query, top_chunks):
                self.citations[cit.citation_id] = cit
        else:
            for chunk in self.chunks:
                cit = self.extract_citation_offline(chunk)
                if cit is not None:
                    self.citations[cit.citation_id] = cit
        return list(self.citations.values())

    def get_citation(self, citation_id: str) -> ClauseCitation:
        return self.citations[citation_id]

    def extract_fee_discount_bps(self, citation: ClauseCitation) -> int:
        if not citation.section_ref.strip():
            raise ValueError("Citation missing section_ref; cannot ground extraction.")
        match = self._DISCOUNT_RE.search(citation.extracted_rule)
        if not match:
            return 0
        bps = int(match.group(1))
        if bps < 0:
            raise ValueError("Negative fee discount bps is invalid.")
        return bps

    def detect_mfn_conflict(self, lp_bps: int, peer_bps: int, mfn_cap_bps: int) -> tuple[bool, int]:
        effective_peer = min(peer_bps, mfn_cap_bps) if mfn_cap_bps > 0 else peer_bps
        if effective_peer > lp_bps:
            return True, effective_peer
        return False, lp_bps
