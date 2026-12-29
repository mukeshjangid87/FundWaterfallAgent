"""Tests closing the grounding bypasses, eval circularity, and --mode llm handling."""

import subprocess
import sys
from decimal import Decimal
from pathlib import Path

from waterfall_agent.models import ClauseCitation, DocumentChunk
from waterfall_agent.strict_grounding import (
    compute_extraction_metrics,
    verify_citation_strict,
)


def test_rejects_bps_mismatch_and_section_number_collision() -> None:
    chunk_50 = DocumentChunk("SL.pdf", 1, 0, "Fee offset is 50 bps per annum.", "h1")
    cit_5 = ClauseCitation(
        citation_id="C1",
        fund_id="F1",
        lp_id="LP1",
        doc_type="SL",
        doc_ref="SL.pdf",
        section_ref="Sec 1",
        extracted_rule="5 bps fee offset",
        confidence=Decimal("0.9"),
        page_num=1,
        chunk_hash="h1",
        quote_span="Fee offset is 50 bps per annum.",
    )
    ok, reason = verify_citation_strict(cit_5, [chunk_50])
    assert not ok
    assert "BPS_MISMATCH" in reason

    chunk_sec = DocumentChunk("SL.pdf", 1, 1, "no discount. Section 25 applies.", "h2")
    cit_25 = ClauseCitation(
        citation_id="C2",
        fund_id="F1",
        lp_id="LP1",
        doc_type="SL",
        doc_ref="SL.pdf",
        section_ref="Sec 25",
        extracted_rule="25 bps discount",
        confidence=Decimal("0.9"),
        page_num=1,
        chunk_hash="h2",
        quote_span="no discount. Section 25 applies.",
    )
    ok2, reason2 = verify_citation_strict(cit_25, [chunk_sec])
    assert not ok2
    assert "BPS_MISMATCH" in reason2


def test_metrics_and_eval_script_honors_mode_llm_flag() -> None:
    report = compute_extraction_metrics({"A", "B"}, {"A", "C"})
    assert report.precision == 0.5
    assert report.recall == 0.5
    assert report.false_positives == ["C"]
    assert report.false_negatives == ["B"]

    repo_root = Path(__file__).resolve().parent.parent
    script = repo_root / "scripts" / "run_grounding_eval.py"
    if script.exists():
        proc = subprocess.run(
            [sys.executable, str(script), "--mode", "llm"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode != 0
        assert (
            "offline mode" in proc.stderr.lower() or "live-eval" in proc.stderr.lower()
        )
