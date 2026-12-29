"""CLI demo for FundWaterfallAgent routing through the single extraction & staging pipeline."""

import argparse
import os
from decimal import Decimal
from pathlib import Path

from waterfall_agent import (
    AuditStore,
    ClauseExtractorRAG,
    HITLQueue,
    HITLStatus,
    LedgerWriter,
    LPCommitment,
    MCPBadge,
    MCPTool,
    WaterfallEngine,
    WaterfallInput,
    compute_and_stage_proposal,
    run_extraction_pipeline,
)

DEFAULT_MODEL = "claude-haiku-4-5"


def _load_dotenv_if_present(repo_root: Path) -> None:
    env_path = repo_root / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, val = line.split("=", 1)
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        os.environ.setdefault(key.strip(), val)


def main() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    _load_dotenv_if_present(repo_root)

    parser = argparse.ArgumentParser(
        description="Fund Waterfall & LP Covenant Agent Demo"
    )
    parser.add_argument("--mode", choices=("offline", "llm"), default="offline")
    parser.add_argument("--db", default=os.getenv("WATERFALL_DB_PATH", ":memory:"))
    args = parser.parse_args()

    model_name = (os.getenv("CLAUDE_MODEL") or DEFAULT_MODEL).strip() or DEFAULT_MODEL
    audit = AuditStore(args.db)
    rag = ClauseExtractorRAG(
        chunk_size=900, overlap=150, mode=args.mode, model=model_name
    )
    engine = WaterfallEngine()
    queue = HITLQueue(audit)
    ledger = LedgerWriter(audit)
    red_post_tool = MCPTool(
        "post_ledger_entry", MCPBadge.RED_WRITE_GATED, ledger.post_entry
    )

    docs_dir = repo_root / "data" / "docs"
    pdf_count, chunk_count = rag.ingest_directory(docs_dir)
    effective_model = model_name if args.mode == "llm" else "deterministic-offline"
    print(
        f"[GREEN] Mode={args.mode} (model={effective_model}) | Loaded {pdf_count} PDFs -> {chunk_count} chunks"
    )

    citations, telemetry = run_extraction_pipeline(
        rag, mode=args.mode, model=model_name
    )
    audit.log_event(
        event_type="EXTRACTION_COMPLETED",
        model_id=telemetry.model_id,
        prompt_hash=telemetry.prompt_hash,
        chunk_hashes=list(telemetry.chunk_hashes),
        input_tokens=telemetry.input_tokens,
        output_tokens=telemetry.output_tokens,
        latency_ms=telemetry.latency_ms,
        payload={"citation_count": len(citations)},
    )
    verified_count = sum(1 for c in citations if c.grounding_verified)
    print(
        f"[GREEN] Extracted {len(citations)} citations ({verified_count} grounding-verified)"
    )

    cap_bps = int(os.getenv("WATERFALL_MFN_CAP_BPS", "50"))
    inp = WaterfallInput(
        fund_id="FUND-PE-IV",
        period="2026-Q2",
        gross_proceeds=Decimal("2000000.00"),
        return_of_capital=Decimal("1000000.00"),
        hurdle_rate=Decimal("0.08"),
        carry_rate=Decimal("0.20"),
        base_mgmt_fee_rate=Decimal("0.0150"),
        closed_periods=("2026-Q1", "2026-Q2"),
    )
    lp = LPCommitment(
        fund_id="FUND-PE-IV",
        lp_id="LP-001",
        commitment_amount=Decimal("10000000.00"),
        total_fund_commitment=Decimal("100000000.00"),
        fee_discount_bps=25,
        has_mfn=True,
        mfn_cap_bps=cap_bps,
    )
    proposal = compute_and_stage_proposal(
        rag=rag,
        engine=engine,
        queue=queue,
        audit=audit,
        lp=lp,
        inp=inp,
        proposal_id="PROP-DEMO-01",
        proposer_id="AGENT-WF-01",
        mfn_cap_bps=cap_bps,
    )
    print(
        f"[HITL] Queued {proposal.proposal_id} kind={proposal.entry_kind.value} amount={proposal.amount}"
    )

    try:
        red_post_tool.invoke(proposal, hitl_approved=False)
    except PermissionError as exc:
        print(f"[GUARD] Blocked unapproved write: {exc}")

    current_status = queue.get_status(proposal.proposal_id)
    if current_status == HITLStatus.PENDING_HITL:
        queue.approve(proposal.proposal_id, reviewer_id="CTRL-01")
    elif current_status == HITLStatus.APPROVED:
        print(
            f"[HITL] {proposal.proposal_id} already APPROVED (reusing persisted state)"
        )
    else:
        raise RuntimeError(
            f"Cannot post {proposal.proposal_id}: HITL status is {current_status.value}"
        )
    proposal.reviewer_id = "CTRL-01"
    first = red_post_tool.invoke(proposal, hitl_approved=True, hitl_queue=queue)
    second = red_post_tool.invoke(proposal, hitl_approved=True, hitl_queue=queue)
    print(
        f"[RED] Posted key={first['idempotency_key']} replay={first['posted_at'] == second['posted_at']}"
    )


if __name__ == "__main__":
    main()
