"""Deterministic waterfall & fee-discount calculation engine.

All monetary calculations use Python Decimal with ROUND_HALF_UP—never IEEE-754 floats.
Every computed allocation produces a typed WaterfallBreakdown and stages as PENDING_HITL.
"""

from decimal import ROUND_HALF_UP, Decimal

from .models import (
    AllocationProposal,
    EntryKind,
    HITLStatus,
    LPCommitment,
    WaterfallBreakdown,
    WaterfallInput,
)

TWO_DP = Decimal("0.01")
ZERO = Decimal("0.00")
ONE = Decimal("1.00")


def _q2(val: Decimal) -> Decimal:
    """Quantize a Decimal amount to 2 decimal places using half-up rounding."""
    return val.quantize(TWO_DP, rounding=ROUND_HALF_UP)


class UngroundedCitationError(ValueError):
    """Raised when staging a proposal from an ungrounded citation without explicit override."""


class MissingOverrideProvenanceError(ValueError):
    """Raised when an override or divergent covenant input lacks explicit provenance."""


class WaterfallEngine:
    """Deterministic Decimal waterfall, GP catch-up, carry split, MFN cap, and TRUE_UP engine."""

    def compute_lp_allocation(
        self,
        lp: LPCommitment,
        inp: WaterfallInput,
        citation_id: str,
        proposal_id: str,
        effective_discount_bps: int | None = None,
        grounding_verified: bool = True,
        allow_ungrounded_override: bool = False,
        override_provenance: str | None = None,
        provenance_warnings: list[str] | None = None,
        proposer_id: str = "AGENT-WF-01",
    ) -> AllocationProposal:
        if not grounding_verified and not allow_ungrounded_override:
            raise UngroundedCitationError(
                f"Blocked proposal {proposal_id}: citation {citation_id} is not grounding-verified. "
                "Pass allow_ungrounded_override=True with override_provenance to stage an override."
            )

        warnings = list(provenance_warnings or [])
        if (allow_ungrounded_override or warnings) and not (
            override_provenance and override_provenance.strip()
        ):
            raise MissingOverrideProvenanceError(
                f"Proposal {proposal_id} requires explicit override_provenance for override/divergent inputs."
            )

        # Enforce MFN cap even if caller passes a higher peer discount.
        requested_bps = (
            lp.fee_discount_bps
            if effective_discount_bps is None
            else effective_discount_bps
        )
        discount_bps = min(requested_bps, lp.mfn_cap_bps)

        risk_flags: list[str] = ["MANDATORY_HITL_ALLOCATION"]
        if not grounding_verified:
            risk_flags.append("UNGROUNDED_CITATION_OVERRIDE")
        if lp.has_mfn and discount_bps > lp.fee_discount_bps:
            risk_flags.append("MFN_OVERRIDE_APPLIED")
        for w in warnings:
            if w not in risk_flags:
                risk_flags.append(w)

        # Pro-rata LP share of fund-level proceeds and ROC.
        share = lp.pro_rata_share
        lp_gross = _q2(inp.gross_proceeds * share)
        lp_roc_cap = _q2(inp.return_of_capital * share)

        # Tier 1: Return of Capital (ROC)
        tier1_roc = min(lp_gross, lp_roc_cap)
        remaining = max(ZERO, lp_gross - tier1_roc)

        # Tier 2: Accrual-period / time-based preferred return (hurdle)
        # Calculated on paid_in_capital (contributed capital) per standard LPA practice;
        # falls back to commitment_amount only when paid_in_capital is zero (flagged).
        if lp.paid_in_capital > ZERO:
            pref_basis = lp.paid_in_capital
            pref_basis_used = "paid_in_capital"
        else:
            pref_basis = lp.commitment_amount
            pref_basis_used = "commitment_amount_fallback"
            risk_flags.append("PREF_BASIS_COMMITMENT_FALLBACK")
        pref_target = _q2(pref_basis * inp.hurdle_rate * inp.accrual_fraction)
        tier2_pref = min(remaining, pref_target)
        remaining = max(ZERO, remaining - tier2_pref)

        # Tier 3: GP Catch-Up tier
        # Exact tier cap formula: pref * carry / (catch_up_rate - carry)
        # Paid up to available remaining cash; split between GP (catch_up_rate)
        # and LP (1 - catch_up_rate) for partial catch-up tiers.
        carry_rate = inp.carry_rate
        lp_split_rate = max(ZERO, ONE - carry_rate)
        catch_up_rate = inp.catch_up_rate

        tier3_catch_up_gp = ZERO
        tier3_catch_up_lp = ZERO
        if (
            carry_rate > ZERO
            and tier2_pref > ZERO
            and remaining > ZERO
            and catch_up_rate > carry_rate
        ):
            catch_up_tier_cap = _q2(
                tier2_pref * carry_rate / (catch_up_rate - carry_rate)
            )
            tier3_total = min(remaining, catch_up_tier_cap)
            tier3_catch_up_gp = _q2(tier3_total * catch_up_rate)
            tier3_catch_up_lp = max(ZERO, tier3_total - tier3_catch_up_gp)
            remaining = max(ZERO, remaining - tier3_total)

        # Tier 4: Residual profit split pro-rata between LP and GP carry
        tier4_lp_split = _q2(remaining * lp_split_rate)
        tier4_gp_carry = max(ZERO, remaining - tier4_lp_split)

        total_gp_carry = _q2(tier3_catch_up_gp + tier4_gp_carry)

        # Fee discount applied as quarterly management fee offset on LP commitment.
        discount_rate = Decimal(discount_bps) / Decimal(10000)
        net_fee_rate = max(Decimal("0.0000"), inp.base_mgmt_fee_rate - discount_rate)
        quarterly_fee = _q2(lp.commitment_amount * net_fee_rate * inp.accrual_fraction)

        net_allocation = max(
            ZERO,
            _q2(
                tier1_roc
                + tier2_pref
                + tier3_catch_up_lp
                + tier4_lp_split
                - quarterly_fee
            ),
        )

        # Closed-period immutability: stage adjustments in closed quarters as TRUE_UP.
        entry_kind = EntryKind.DISTRIBUTION
        if inp.period in inp.closed_periods:
            entry_kind = EntryKind.TRUE_UP
            risk_flags.append("CLOSED_PERIOD_TRUE_UP")

        tier_sum = _q2(
            tier1_roc
            + tier2_pref
            + tier3_catch_up_gp
            + tier3_catch_up_lp
            + tier4_lp_split
            + tier4_gp_carry
        )
        assert tier_sum == lp_gross, (
            f"Waterfall breakdown reconciliation failed for {proposal_id}: "
            f"tiers sum to {tier_sum}, expected gross_proceeds_share {lp_gross}"
        )

        breakdown = WaterfallBreakdown(
            fund_id=inp.fund_id,
            lp_id=lp.lp_id,
            period=inp.period,
            pro_rata_share=share,
            gross_proceeds_share=lp_gross,
            tier1_roc=tier1_roc,
            tier2_preferred_return=tier2_pref,
            tier3_gp_catch_up=tier3_catch_up_gp,
            tier3_lp_catch_up=tier3_catch_up_lp,
            tier4_lp_split=tier4_lp_split,
            tier4_gp_carry=tier4_gp_carry,
            quarterly_mgmt_fee=quarterly_fee,
            effective_discount_bps=discount_bps,
            net_lp_allocation=net_allocation,
            total_gp_carry=total_gp_carry,
            pref_basis_used=pref_basis_used,
        )

        posting_period = inp.posting_period or inp.period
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
            breakdown=breakdown,
            override_provenance=override_provenance,
        )
