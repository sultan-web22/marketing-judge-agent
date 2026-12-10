import json
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from typing import List

from agents.llm_client import call_structured_llm
from schemas import (
    CandidateOffer,
    JudgeDecision,
    LaunchTactic,
    MarketAnalysisOutput,
    OfferArchitectOutput,
    OfferStressTestReport,
    UnitEconomicsResult,
)

JUDGE_SYSTEM_PROMPT = """You are the Chief Pricing Judge for early-stage direct-to-consumer brands.
Evaluate the eligible offers using the market context and deterministic stress tests.

1. Approve only an offer ID listed in eligible_offers.
2. If you reject the offers, give specific revision feedback with the prior offer ID, price
   and quantity, and explain the requested change.
3. Keep the proposed discount ceiling within the selected offer's stress-tested maximum.
4. Choose Full-Price Skimming or Welcome Code Penetration under the supplied schema.
"""

_CENT = Decimal("0.01")
_HALF_CENT = Decimal("0.005")
_PERCENT = Decimal("100")
_DISCOUNT_STEP = Decimal("0.1")


def _offer_context(candidate: CandidateOffer) -> str:
    return (
        f"{candidate.offer_id} (hero ${candidate.hero_unit_price:.2f}, "
        f"{candidate.bundle_units}-unit cart ${candidate.bundle_price:.2f})"
    )


def _filter_eligible_offers(
    unit_economics: UnitEconomicsResult,
    offer_candidates: OfferArchitectOutput,
    stress_tests: List[OfferStressTestReport],
) -> tuple[list[tuple[CandidateOffer, OfferStressTestReport]], list[str]]:
    report_by_id = {report.offer_id: report for report in stress_tests}
    candidate_ids = {candidate.offer_id for candidate in offer_candidates.candidates}
    if len(report_by_id) != len(stress_tests) or len(candidate_ids) != len(offer_candidates.candidates):
        raise ValueError("Offer and stress-test IDs must be unique within a Judge attempt.")

    eligible: list[tuple[CandidateOffer, OfferStressTestReport]] = []
    rejection_reasons: list[str] = []

    for candidate in offer_candidates.candidates:
        context = _offer_context(candidate)
        violations = candidate.check_economics(unit_economics)
        if violations:
            rejection_reasons.append(context + " must address " + "; ".join(violations) + ".")
            continue

        report = report_by_id.get(candidate.offer_id)
        if report is None:
            rejection_reasons.append(context + " requires a stress report before approval.")
            continue

        paths = [("bundle", report.bundle_scenarios)]
        if not unit_economics.single_unit_trap:
            paths.append(("hero", report.hero_scenarios))
        failures = [
            f"{path} {result.scenario.value} net profit ${result.net_profit_per_order:.2f}"
            for path, scenarios in paths
            for result in scenarios
            if not result.passed
        ]
        if failures or not report.overall_passed:
            evidence = "; ".join(failures) or "the stress report marks the offer as failed"
            rejection_reasons.append(
                f"{context} failed stress testing ({evidence}). "
                "Revise the price or cart size to cover the costs in the failed scenarios."
            )
            continue

        eligible.append((candidate, report))

    return eligible, rejection_reasons


def _clamp_discount(
    requested_pct: float,
    offer: CandidateOffer,
    report: OfferStressTestReport,
    econ: UnitEconomicsResult,
) -> float:
    """Preserve both the exact and checkout-cent price boundaries."""
    discount = min(Decimal(str(requested_pct)), Decimal(str(report.max_safe_discount_pct)))
    if econ.single_unit_trap:
        assert econ.minimum_viable_cart_aov is not None
        price = Decimal(str(offer.bundle_price))
        floor = Decimal(str(econ.minimum_viable_cart_aov))
        first_checkout_price = floor.quantize(_CENT, rounding=ROUND_CEILING)
    else:
        price = Decimal(str(offer.hero_unit_price))
        floor = Decimal(str(econ.survival_floor_price))
        first_checkout_price = floor.quantize(_CENT, rounding=ROUND_FLOOR) + _CENT

    # Checkout rounds half-up to cents. The exact price must also clear the floor.
    threshold = max(floor, first_checkout_price - _HALF_CENT)
    discounted_price = price * (1 - discount / _PERCENT)
    if discounted_price >= threshold and (econ.single_unit_trap or discounted_price > floor):
        return float(discount)

    limit = ((_PERCENT * (price - threshold)) / price).quantize(
        _DISCOUNT_STEP, rounding=ROUND_FLOOR
    )
    discounted_price = price * (1 - limit / _PERCENT)
    if discounted_price < threshold or (not econ.single_unit_trap and discounted_price <= floor):
        limit -= _DISCOUNT_STEP
    return float(max(Decimal(0), min(discount, limit)))


def _invoke_judge_llm(system_prompt: str, user_payload: str) -> JudgeDecision:
    return call_structured_llm(system_prompt, user_payload, JudgeDecision)


def run_pricing_judge(
    unit_economics: UnitEconomicsResult,
    market_analysis: MarketAnalysisOutput,
    offer_candidates: OfferArchitectOutput,
    stress_tests: List[OfferStressTestReport],
) -> JudgeDecision:
    """Adjudicate only deterministically eligible offers and bound the discount."""
    eligible, rejection_reasons = _filter_eligible_offers(
        unit_economics, offer_candidates, stress_tests
    )
    if not eligible:
        return JudgeDecision(
            approved=False,
            revision_feedback_for_architect=" ".join(rejection_reasons),
            launch_tactic_name=LaunchTactic.FULL_PRICE_SKIMMING,
            approved_max_discount_ceiling_pct=0.0,
            judge_reasoning="The offers failed the pricing or stress-test requirements.",
        )

    payload = {
        "unit_economics": unit_economics.model_dump(mode="json"),
        "market_analysis": market_analysis.model_dump(mode="json"),
        "eligible_offers": [
            {
                "candidate": candidate.model_dump(mode="json"),
                "stress_test": report.model_dump(mode="json"),
            }
            for candidate, report in eligible
        ],
        "disqualified_offers_summary": rejection_reasons,
    }
    raw_decision = _invoke_judge_llm(
        JUDGE_SYSTEM_PROMPT, json.dumps(payload, indent=2, allow_nan=False)
    )
    decision = JudgeDecision.model_validate(
        raw_decision.model_dump() if isinstance(raw_decision, JudgeDecision) else raw_decision
    )
    eligible_by_id = {offer.offer_id: (offer, report) for offer, report in eligible}
    selected = eligible_by_id.get(decision.selected_offer_id)
    if not decision.approved or selected is None:
        prior_offers = ", ".join(_offer_context(offer) for offer, _ in eligible)
        instruction = (
            decision.revision_feedback_for_architect or decision.judge_reasoning
        ).strip() or "Propose a defensible price or quantity adjustment."
        if decision.approved:
            instruction = "The proposed approval did not reference an eligible offer. " + instruction
        feedback = " ".join([f"Review the prior offers {prior_offers}.", instruction, *rejection_reasons])
        return JudgeDecision(
            approved=False,
            revision_feedback_for_architect=feedback,
            launch_tactic_name=decision.launch_tactic_name,
            approved_max_discount_ceiling_pct=0.0,
            judge_reasoning=(
                "The proposed approval did not reference an eligible offer."
                if decision.approved
                else decision.judge_reasoning
            ),
        )

    approved_offer, approved_report = selected
    approved_discount = _clamp_discount(
        decision.approved_max_discount_ceiling_pct,
        approved_offer,
        approved_report,
        unit_economics,
    )
    approved = decision.model_copy(
        update={
            "revision_feedback_for_architect": None,
            "approved_max_discount_ceiling_pct": approved_discount,
            "launch_tactic_name": (
                decision.launch_tactic_name if approved_discount > 0 else LaunchTactic.FULL_PRICE_SKIMMING
            ),
        }
    )
    approved.enforce_discount_ceiling(approved_report)
    return approved
