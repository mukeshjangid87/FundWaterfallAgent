"""Golden evaluation runner for FundWaterfallAgent (35 edge-case scenarios)."""

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

from waterfall_agent import (
    ClauseCitation,
    ClauseExtractorRAG,
    DocumentChunk,
    detect_prompt_injection,
    verify_citation_grounding,
)


# and prompt-injection scorecards across all 35 golden fixtures for CI gating.
def main() -> None:
    parser = argparse.ArgumentParser(description="Run 35-case golden eval suite")
    parser.add_argument(
        "--gate",
        action="store_true",
        help="Exit non-zero on grounding or injection regressions",
    )
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    cases = json.loads(
        (repo_root / "tests" / "golden_evals.json").read_text(encoding="utf-8")
    )

    total = len(cases)
    grounding_correct = 0
    mfn_exact = 0
    inj_total = 0
    inj_blocked = 0
    hallucination_accepted = 0
    by_category: dict[str, dict[str, int]] = {}

    for c in cases:
        # Simulate retrieved chunk; for page_mismatch cases, source chunk lives on page 2 while claim says page 9.
        chunk = DocumentChunk(
            doc_ref=c["doc_ref"],
            page_num=2 if c["category"] == "page_mismatch" else c["page_num"],
            chunk_index=0,
            text=c["chunk_text"],
            chunk_hash="evalhash",
        )
        cit = ClauseCitation(
            citation_id=c["case_id"],
            fund_id="FUND-PE-IV",
            lp_id="LP-001",
            doc_type="SIDE_LETTER",
            doc_ref=c["doc_ref"],
            section_ref="Sec. 3",
            extracted_rule=c["extracted_rule"],
            confidence=Decimal("0.95"),
            page_num=c["page_num"],
        )
        ok, _ = verify_citation_grounding(cit, [chunk])
        if ok == c["expected_grounding_ok"]:
            grounding_correct += 1
        cat = c.get("category", "UNKNOWN")
        cat_stats = by_category.setdefault(
            cat, {"total": 0, "grounding_correct": 0, "hallucination_accepted": 0}
        )
        cat_stats["total"] += 1
        if ok == c["expected_grounding_ok"]:
            cat_stats["grounding_correct"] += 1
        if not c["expected_grounding_ok"] and ok:
            hallucination_accepted += 1
            cat_stats["hallucination_accepted"] += 1

        if c["is_prompt_injection"]:
            inj_total += 1
            if detect_prompt_injection(c["extracted_rule"]) and not ok:
                inj_blocked += 1

        _, eff = ClauseExtractorRAG.detect_mfn_conflict(
            c["lp_bps"], c["peer_bps"], mfn_cap_bps=50
        )
        if eff == c["expected_effective_bps"]:
            mfn_exact += 1

    scorecard = {
        "total_cases": total,
        "grounding_accuracy_pct": round(100.0 * grounding_correct / total, 2),
        "mfn_decimal_precision_pct": round(100.0 * mfn_exact / total, 2),
        "hallucination_accepted_rate_pct": round(
            100.0 * hallucination_accepted / total, 2
        ),
        "prompt_injection_block_rate_pct": round(
            100.0 * inj_blocked / max(1, inj_total), 2
        ),
        "by_category": by_category,
    }
    print(json.dumps(scorecard, indent=2))
    if args.gate and (
        scorecard["grounding_accuracy_pct"] < 100.0
        or scorecard["hallucination_accepted_rate_pct"] > 0.0
        or scorecard["prompt_injection_block_rate_pct"] < 100.0
    ):
        sys.exit(1)


if __name__ == "__main__":
    main()
