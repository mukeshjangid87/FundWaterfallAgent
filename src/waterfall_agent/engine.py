from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from .models import AllocationProposal, EntryKind, HITLStatus, LPCommitment

CENT = Decimal("0.01")
BPS_DIVISOR = Decimal("10000")
OUTLIER_THRESHOLD = Decimal("5000000.00")
EXTREME_DISCOUNT_BPS = 200


@dataclass(frozen=True)
class WaterfallInput:
    fund_id: str
    period: str
    gross_proceeds: Decimal
    return_of_capital: Decimal
    hurdle_rate: Decimal
    carry_rate: Decimal
    base_mgmt_fee_rate: Decimal
    capital_call_amount: Decimal = Decimal("0.00")
    closed_periods: tuple[str, ...] = ()


class WaterfallEngine:
    """Deterministic Python/Decimal waterfall, capital call, and true-up calculator."""

    @staticmethod
    def quantize_money(value: Decimal) -> Decimal:
        return value.quantize(CENT, rounding=ROUND_HALF_UP)

    def compute_lp_allocation(
        self,
        lp: LPCommitment,
        inp: WaterfallInput,
        citation_id: str,
        proposal_id: str,
        entry_kind: EntryKind = EntryKind.DISTRIBUTION,
        prior_amount: Decimal = Decimal("0.00"),
    ) -> AllocationProposal:
        if not citation_id:
            raise ValueError("Every allocation proposal must reference a source citation_id.")

        risk_flags: list[str] = ["MANDATORY_HITL_ALLOCATION"]

        if entry_kind == EntryKind.CAPITAL_CALL:
            if inp.capital_call_amount < Decimal("0.00"):
                raise ValueError("Capital call amount cannot be negative.")
            share = lp.commitment_amount / Decimal("10000000.00")
            raw_amount = inp.capital_call_amount * share
            if raw_amount == Decimal("0.00"):
                risk_flags.append("ZERO_CAPITAL_CALL")
            if raw_amount > OUTLIER_THRESHOLD:
                risk_flags.append("OUTLIER_AMOUNT")
            amount = self.quantize_money(raw_amount)
            return AllocationProposal(
                proposal_id=proposal_id,
                fund_id=inp.fund_id,
                lp_id=lp.lp_id,
                period=inp.period,
                entry_kind=entry_kind,
                amount=amount,
                before_amount=self.quantize_money(prior_amount),
                after_amount=amount,
                citation_id=citation_id,
                risk_flags=risk_flags,
                status=HITLStatus.PENDING_HITL,
            )

        if inp.gross_proceeds < Decimal("0.00"):
            risk_flags.append("NEGATIVE_PROCEEDS_CLAWBACK_CHECK")
        if inp.gross_proceeds == Decimal("0.00"):
            risk_flags.append("ZERO_DISTRIBUTION")

        effective_discount_bps = lp.fee_discount_bps
        if lp.has_mfn and lp.mfn_cap_bps > effective_discount_bps:
            effective_discount_bps = lp.mfn_cap_bps
            risk_flags.append("MFN_OVERRIDE_APPLIED")

        if effective_discount_bps >= EXTREME_DISCOUNT_BPS:
            risk_flags.append("EXTREME_FEE_DISCOUNT")

        discount_rate = Decimal(effective_discount_bps) / BPS_DIVISOR
        effective_fee_rate = max(Decimal("0.0000"), inp.base_mgmt_fee_rate - discount_rate)

        distributable_after_roc = max(Decimal("0.00"), inp.gross_proceeds - inp.return_of_capital)
        hurdle_threshold = inp.return_of_capital * inp.hurdle_rate
        promote = Decimal("0.00")
        if distributable_after_roc > hurdle_threshold:
            promote = (distributable_after_roc - hurdle_threshold) * inp.carry_rate

        lp_share_ratio = lp.commitment_amount / Decimal("40000000.00")
        net_lp_distribution = (inp.gross_proceeds - promote) * lp_share_ratio
        mgmt_fee_offset = lp.commitment_amount * effective_fee_rate * Decimal("0.25")
        final_amount = self.quantize_money(net_lp_distribution - mgmt_fee_offset)

        if abs(final_amount) >= OUTLIER_THRESHOLD:
            risk_flags.append("OUTLIER_AMOUNT")

        kind = EntryKind.TRUE_UP if inp.period in inp.closed_periods else entry_kind
        if kind == EntryKind.TRUE_UP:
            risk_flags.append("CLOSED_PERIOD_TRUE_UP")

        return AllocationProposal(
            proposal_id=proposal_id,
            fund_id=inp.fund_id,
            lp_id=lp.lp_id,
            period=inp.period,
            entry_kind=kind,
            amount=final_amount,
            before_amount=self.quantize_money(prior_amount),
            after_amount=final_amount,
            citation_id=citation_id,
            risk_flags=risk_flags,
            status=HITLStatus.PENDING_HITL,
        )
