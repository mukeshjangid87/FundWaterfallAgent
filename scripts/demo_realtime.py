import argparse
import json
import os
import re
from decimal import Decimal
from pathlib import Path

from waterfall_agent import (
    ClauseCitation,
    ClauseExtractorRAG,
    HITLQueue,
    LPCommitment,
    LedgerWriter,
    MCPBadge,
    MCPTool,
    WaterfallEngine,
    WaterfallInput,
)

DEFAULT_MODEL = "claude-haiku-4-5"


def _load_dotenv_if_present(repo_root: Path) -> None:
    env_path = repo_root / ".env"
    if not env_path.exists():
        return
    try:
        from dotenv import load_dotenv  # type: ignore[import-not-found]
        load_dotenv(env_path)
        return
    except ImportError:
        pass

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("\"", "'"):
            val = val[1:-1]
        os.environ.setdefault(key, val)


def _strip_code_fences(text: str) -> str:
    cleaned = text.strip()
    if not cleaned.startswith("```"):
        return cleaned
    lines = [ln for ln in cleaned.splitlines() if not ln.strip().startswith("```")]
    return "\n".join(lines).strip()


def _parse_citations_json(raw_text: str) -> list[ClauseCitation]:
    cleaned = _strip_code_fences(raw_text)
    if not cleaned:
        raise RuntimeError("LLM returned an empty response when JSON array was expected.")

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\[.*\]", cleaned, flags=re.DOTALL)
        if not match:
            raise RuntimeError(
                f"LLM response was not valid JSON. First 300 chars: {cleaned[:300]!r}"
            )
        data = json.loads(match.group(0))

    if isinstance(data, dict) and isinstance(data.get("citations"), list):
        items = data["citations"]
    elif isinstance(data, list):
        items = data
    else:
        raise RuntimeError(f"Expected JSON list of citations, got: {type(data).__name__}")

    citations: list[ClauseCitation] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        citations.append(
            ClauseCitation(
                citation_id=str(item["citation_id"]).strip(),
                fund_id=str(item["fund_id"]).strip(),
                lp_id=item.get("lp_id"),
                doc_type=str(item["doc_type"]).strip(),
                doc_ref=str(item["doc_ref"]).strip(),
                section_ref=str(item["section_ref"]).strip(),
                extracted_rule=str(item["extracted_rule"]).strip(),
                confidence=Decimal(str(item.get("confidence", "0.90"))),
                page_num=item.get("page_num"),
            )
        )
    if not citations:
        raise RuntimeError(f"LLM returned zero usable citation objects: {cleaned[:300]!r}")
    return citations


def run_offline_extraction(rag: ClauseExtractorRAG) -> list[ClauseCitation]:
    """Purely offline extraction (0 tokens, no API key or anthropic SDK required)."""
    citations: list[ClauseCitation] = []
    for chunk in rag.chunks:
        cit = rag.extract_citation_offline(chunk)
        if cit is not None:
            rag.citations[cit.citation_id] = cit
            citations.append(cit)
    return list(rag.citations.values())


def run_llm_extraction(rag: ClauseExtractorRAG, model: str) -> list[ClauseCitation]:
    """Live LLM extraction using Anthropic Messages API on retrieved PDF chunks."""
    api_key = (os.getenv("ANTHROPIC_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError(
            "ANTHROPIC_API_KEY is missing. Add it to .env at the repo root or run with --mode offline."
        )

    try:
        from anthropic import Anthropic  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "The 'anthropic' package is not installed. Run: pip install -e '.[llm]'"
        ) from exc

    queries = [
        "CITATION_ID hurdle carry fee discount LPA",
        "SIDE_LETTER discount bps LP-001",
        "MFN election bps LP-002",
        "QUARTERLY_FIN gross proceeds return of capital 2026-Q2",
    ]
    selected_chunks = {}
    for q in queries:
        for chunk in rag.retrieve(q, top_k=3):
            selected_chunks[(chunk.doc_ref, chunk.page_num, chunk.chunk_index)] = chunk

    passages = "\n\n".join(
        f"[DOC={c.doc_ref} PAGE={c.page_num}]\n{c.text}"
        for c in selected_chunks.values()
    )

    system_prompt = (
        "You are a strict financial document extraction engine. "
        "Output ONLY a valid JSON array with no markdown fences and no commentary."
    )
    user_prompt = (
        "Extract grounded citations from the passages below. "
        "Return a JSON array where each element has exact keys: "
        "citation_id, fund_id, lp_id (string or null), doc_type, doc_ref, "
        "section_ref, extracted_rule, confidence (number), page_num (integer).\n\n"
        f"{passages}"
    )

    client = Anthropic(api_key=api_key)
    msg = client.messages.create(
        model=model,
        max_tokens=1200,
        temperature=0,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    )

    blocks = getattr(msg, "content", None) or []
    raw_text = "\n".join(
        getattr(b, "text", "") for b in blocks if getattr(b, "type", "") == "text" or hasattr(b, "text")
    ).strip()

    citations = _parse_citations_json(raw_text)
    for cit in citations:
        rag.citations[cit.citation_id] = cit
    return list(rag.citations.values())


def main() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    _load_dotenv_if_present(repo_root)

    parser = argparse.ArgumentParser(description="Fund Waterfall & LP Covenant Agent Demo")
    parser.add_argument(
        "--mode",
        choices=("offline", "llm"),
        default="offline",
        help="Execution mode: 'offline' (purely deterministic, 0 tokens) or 'llm' (live Claude API).",
    )
    args = parser.parse_args()

    model_name = (os.getenv("CLAUDE_MODEL") or DEFAULT_MODEL).strip() or DEFAULT_MODEL

    rag = ClauseExtractorRAG(chunk_size=900, overlap=150, mode="offline", model=model_name)
    engine = WaterfallEngine()
    queue = HITLQueue()
    ledger = LedgerWriter()

    red_post_tool = MCPTool(
        name="post_ledger_entry",
        badge=MCPBadge.RED_WRITE_GATED,
        handler=ledger.post_entry,
    )

    # 1. Green-channel PDF ingestion & chunking
    docs_dir = repo_root / "data" / "docs"
    pdf_count, chunk_count = rag.ingest_directory(docs_dir)
    print(
        f"[GREEN] Mode={args.mode} (model={model_name}) | Loaded {pdf_count} PDFs -> "
        f"{chunk_count} overlapping chunks"
    )

    # 2. Cleanly split extraction path
    if args.mode == "llm":
        citations = run_llm_extraction(rag, model=model_name)
    else:
        citations = run_offline_extraction(rag)

    print(f"[GREEN] Extracted {len(citations)} grounded citations (mode={args.mode})")

    sl_cit = rag.get_citation("CIT-SL-001")
    mfn_cit = rag.get_citation("CIT-MFN-001")
    lp_bps = rag.extract_fee_discount_bps(sl_cit)
    peer_bps = rag.extract_fee_discount_bps(mfn_cit)
    has_conflict, effective_bps = rag.detect_mfn_conflict(
        lp_bps=lp_bps, peer_bps=peer_bps, mfn_cap_bps=50
    )
    print(
        f"[GREEN] MFN conflict={has_conflict}, lp_bps={lp_bps} -> "
        f"effective_discount_bps={effective_bps} (source={mfn_cit.doc_ref} {mfn_cit.section_ref})"
    )

    # 3. Deterministic Decimal waterfall + closed-period true-up staging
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
        fee_discount_bps=lp_bps,
        has_mfn=True,
        mfn_cap_bps=50,
    )
    proposal = engine.compute_lp_allocation(
        lp=lp,
        inp=inp,
        citation_id=mfn_cit.citation_id,
        proposal_id="PROP-DEMO-01",
    )
    queue.enqueue(proposal)
    print(
        f"[HITL] Queued {proposal.proposal_id} kind={proposal.entry_kind.value} "
        f"amount={proposal.amount} flags={proposal.risk_flags} status={proposal.status.value}"
    )

    # 4. Guard check: block unapproved Red-channel write
    try:
        red_post_tool.invoke(proposal, hitl_approved=False)
    except PermissionError as exc:
        print(f"[GUARD] Blocked unapproved write: {exc}")

    # 5. Maker-checker approval + idempotent Red-channel write
    queue.approve(proposal.proposal_id, reviewer_id="CTRL-01")
    first = red_post_tool.invoke(proposal, hitl_approved=True)
    second = red_post_tool.invoke(proposal, hitl_approved=True)
    print(
        f"[RED] Posted key={first['idempotency_key']} "
        f"ledger_count={ledger.count()} same_timestamp={first['posted_at'] == second['posted_at']}"
    )


if __name__ == "__main__":
    main()
