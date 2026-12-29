"""Run corpus/fixture grounding evaluation and print non-circular metrics."""

from __future__ import annotations

import argparse
import json
from decimal import Decimal
from pathlib import Path

from waterfall_agent.models import ClauseCitation, DocumentChunk
from waterfall_agent.strict_grounding import (
    compute_extraction_metrics,
    verify_citation_strict,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate citation grounding precision/recall"
    )
    parser.add_argument("--fixture", default="data/eval/gold_citations.json")
    parser.add_argument("--mode", choices=("offline", "llm"), default="offline")
    args = parser.parse_args()

    if args.mode == "llm":
        raise SystemExit(
            "LLM eval mode requires an explicit live-eval harness with recorded responses; "
            "refusing to silently fall back to offline mode."
        )

    payload = json.loads(Path(args.fixture).read_text(encoding="utf-8"))
    cases = payload["cases"]
    expected_ids = {c["citation_id"] for c in cases if c["expected_verified"]}
    predicted_ids: set[str] = set()

    for idx, c in enumerate(cases):
        chunk = DocumentChunk(
            doc_ref=c["doc_ref"],
            page_num=c["page_num"],
            chunk_index=idx,
            text=c["quote_span"],
            chunk_hash=f"eval-hash-{idx}",
        )
        cit = ClauseCitation(
            citation_id=c["citation_id"],
            fund_id="FUND-PE-IV",
            lp_id="LP-001",
            doc_type="SIDE_LETTER",
            doc_ref=c["doc_ref"],
            section_ref="Sec. 1",
            extracted_rule=c["extracted_rule"],
            confidence=Decimal("0.95"),
            page_num=c["page_num"],
            chunk_hash=chunk.chunk_hash,
            quote_span=c["quote_span"],
        )
        ok, reason = verify_citation_strict(cit, [chunk])
        if ok:
            predicted_ids.add(c["citation_id"])
        print(f"{c['citation_id']}: verified={ok} reason={reason}")

    report = compute_extraction_metrics(expected_ids, predicted_ids)
    print(json.dumps(report.__dict__, indent=2))


if __name__ == "__main__":
    main()
