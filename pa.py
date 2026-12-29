#!/usr/bin/env python3
"""Put all 6 Pillar 7 sub-pointers inside table row 7 and remove duplicate section."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROW_7_CELL = (
    "<strong>Chunking &amp; lineage:</strong> Today (v3.2.4) <code>pypdf</code> + sliding window "
    "(<code>900</code>/<code>150</code>, SHA-256 <code>chunk_hash</code>); GA: layout/section or "
    "parent-child chunks keeping <code>page_num</code>.<br>"
    "<strong>Hybrid retrieval:</strong> Today (v3.2.4) deterministic <code>SYNONYM_MAP</code>; "
    "GA (ADR-014): BM25 + <code>pgvector</code> + RRF + rerank, pre-query ACL filters, "
    "negation/supersession.<br>"
    "<strong>Prefix &amp; KV-cache hygiene:</strong> Today (v3.2.4) in-process "
    "<code>VersionedLRUCache</code> (<code>(corpus_version, key)</code>); GA: Redis/Valkey "
    "keyed by <code>(tenant_id, corpus_version, acl_hash, prompt_hash, model_id)</code>.<br>"
    "<strong>Throughput &amp; queues:</strong> Today (v3.2.4) low-concurrency pilot "
    "(<code>offline</code> default, Haiku <code>temperature=0</code>); GA: split TTFT vs. "
    "batch, Little's Law (L = &lambda;W), bounded tiered queues &amp; admission control.<br>"
    "<strong>Adaptation boundaries:</strong> Today (v3.2.4) prompting + RAG + "
    "<code>verify_citation_grounding()</code>; GA: LoRA/QLoRA, DPO, RLVR/GRPO gated on "
    "frozen capability/math slices.<br>"
    "<strong>Multi-tenancy:</strong> Today (v3.2.4) SQLite + HS256 JWT; GA (ADR-006): "
    "PostgreSQL + <code>pgvector</code> (row/namespace/silo), RPM/TPM quotas &amp; offboarding TTLs."
)

ROW_7_LINE = f"| **7** | **AI Data, Retrieval & Serving Architecture** | {ROW_7_CELL} |"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--path",
        type=Path,
        default=Path("FundWaterfallAgent/docs/FDE_SCORECARD.md"),
    )
    args = parser.parse_args()

    if not args.path.is_file():
        print(f"ERROR: Not found: {args.path}", file=sys.stderr)
        return 2

    text = args.path.read_text(encoding="utf-8")

    # Fix header spacing & row 4 drift if still present
    text = text.replace("| # | Dimension | How `FundWaterfallAgent ` Answers It |", "| # | Dimension | How `FundWaterfallAgent` Answers It |")
    text = text.replace(
        "scoped `Idempotency-Key` (`fund_id:lp_id:period:entry_kind`). Transient `502`/timeout errors retry with exponential backoff; permanent `400`/exhausted errors go to `dead_letter_queue`; posted mistakes are fixed via offsetting negative `REVERSAL` entries",
        "scoped `Idempotency-Key` (`fund_id:lp_id:period:entry_kind`, plus `:{reverses_key}` for reversals; intra-quarter event IDs queued in `SCOPING.md`). Transient `502`/timeout errors retry with exponential backoff; permanent `400`/exhausted errors go to `dead_letter_queue`; posted mistakes are fixed via offsetting append-only `REVERSAL` entries",
    )

    # Replace existing row 7 (if already inserted) or insert right after row 6
    if re.search(r"^\| \*\*7\*\* \|.*$", text, flags=re.M):
        text = re.sub(r"^\| \*\*7\*\* \|.*$", ROW_7_LINE, text, count=1, flags=re.M)
    else:
        text = re.sub(
            r"(^\| \*\*6\*\* \|.*$)",
            rf"\1\n{ROW_7_LINE}",
            text,
            count=1,
            flags=re.M,
        )

    # Remove the standalone ##/### 7. section right before the 12-Item scorecard
    text = re.sub(
        r"\n+#{2,3} 7\. AI Data, Retrieval & Serving Architecture — FundWaterfallAgent\n.*?(?=\n# 12-Item Senior FDE Readiness Scorecard)",
        "\n",
        text,
        flags=re.S,
    )

    args.path.write_text(text, encoding="utf-8")
    print(f"UPDATED: {args.path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
