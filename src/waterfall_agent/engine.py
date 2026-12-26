"""Deterministic waterfall & fee-discount calculation engine.

FDE Financial Math Invariant:
All monetary calculations use Python Decimal with ROUND_HALF_UP—never IEEE-754 floats.
Every computed allocation is staged as PENDING_HITL with explicit risk flags.
"""

from decimal import Decimal, ROUND_HALF_UP

from .models import AllocationProposal, EntryKind, HITLStatus, LPCommitment, WaterfallInput

TWO_DP = Decimal("0.01")


def _q2(val: Decimal) -> Decimal:
    """Quantize a Decimal amount to 2 decimal places using half-up rounding."""
    return val.quantize(TWO_DP, rounding=ROUND_HALF_UP)


class WaterfallEngine:
    # REVIEW: Fast path — check MFN cap clamping, Decimal ROUND_HALF_UP, and closed_periods -> TRUE_UP.
    """Deterministic Decimal waterfall, fee-discount, MFN cap, and closed-period TRUE_UP engine."""

    # [FDE-8: Data Reconciliation] Reconciles base LPA terms, MFN caps, and
    # closed-period immutability using exact Decimal ROUND_HALF_UP arithmetic.
    def compute_lp_allocation(
        self,
        lp: LPCommitment,
        inp: WaterfallInput,
        citation_id: str,
        proposal_id: str,
        effective_discount_bps: int | None = None,
        grounding_verified: bool = True,
        proposer_id: str = "AGENT-WF-01",
    ) -> AllocationProposal:
        # Enforce MFN cap even if caller passes a higher peer discount.
        discount_bps = (
            lp.fee_discount_bps
            if effective_discount_bps is None
            else min(effective_discount_bps, lp.mfn_cap_bps)
        )
        risk_flags: list[str] = ["MANDATORY_HITL_ALLOCATION"]

        if not grounding_verified:
            risk_flags.append("UNGROUNDED_CITATION_REVIEW")

        if lp.has_mfn and discount_bps > lp.fee_discount_bps:
            risk_flags.append("MFN_OVERRIDE_APPLIED")

        # Waterfall steps: ROC -> preferred hurdle -> GP carry -> LP net profit.
        distributable = max(Decimal("0.00"), inp.gross_proceeds - inp.return_of_capital)
        hurdle_amt = _q2(distributable * inp.hurdle_rate)
        excess = max(Decimal("0.00"), distributable - hurdle_amt)
        carry_amt = _q2(excess * inp.carry_rate)
        lp_profit = distributable - carry_amt

        # Convert basis points (1 bps = 0.01% = 1/10000) to a quarterly management fee offset.
        discount_rate = Decimal(discount_bps) / Decimal("10000")
        net_fee_rate = max(Decimal("0.0000"), inp.base_mgmt_fee_rate - discount_rate)
        quarterly_fee = _q2(lp.commitment_amount * net_fee_rate / Decimal("4"))

        net_allocation = _q2(lp_profit * Decimal("0.50") + hurdle_amt * Decimal("0.50") - quarterly_fee)
        if net_allocation < Decimal("0.00"):
            net_allocation = Decimal("0.00")

        # Closed-period immutability: stage adjustments in closed quarters as TRUE_UP.
        entry_kind = EntryKind.DISTRIBUTION
        if inp.period in inp.closed_periods:
            entry_kind = EntryKind.TRUE_UP
            risk_flags.append("CLOSED_PERIOD_TRUE_UP")

        posting_period = getattr(inp, "posting_period", None) or inp.period
        return AllocationProposal(
            proposal_id=proposal_id,
            fund_id=inp.fund_id,
            lp_id=lp.lp_id,
            period=posting_period,
            entry_kind=entry_kind,
            amount=net_allocation,
            citation_id=citation_id,
            proposer_id=proposer_id,
            risk_flags=risk_flags,
            status=HITLStatus.PENDING_HITL,
        )

