"""Run the pricing stages and route exhausted proposals to founder-facing recovery."""

from openai import OpenAIError

from agents.market_analyst import run_market_analyst
from agents.offer_architect import run_offer_architect
from agents.pricing_judge import run_pricing_judge
from agents.report_writer import run_report_writer
from engines.stress_test import run_stress_test
from engines.unit_economics import UnviableUnitEconomicsError, compute_unit_economics
from schemas import (
    FinalDeliverable,
    InternalPipelineState,
    NoViableOfferRecovery,
    OfferStressTestReport,
    PricingInput,
    UnitEconomicsResult,
)

MAX_RETRIES = 2


class PricingInferenceError(RuntimeError):
    """Inference could not complete a pricing run."""


def _recovery_deliverable(
    recovery: NoViableOfferRecovery, economics: UnitEconomicsResult | None = None
) -> FinalDeliverable:
    return FinalDeliverable(
        is_viable=False,
        executive_summary=recovery.headline_message,
        unit_economics_health_summary=recovery.minimal_adjustment_required,
        competitor_positioning_summary="",
        assumed_benchmarks_disclosure=economics.assumed_defaults_notes if economics else [],
        no_viable_offer=recovery,
    )


def _recover_unit_economics(error: UnviableUnitEconomicsError) -> FinalDeliverable:
    reduction = error.required_cogs_reduction_pct
    if reduction is None:
        adjustment = "Review and reduce the expected return rate before setting a launch price."
        steps = ["Check return assumptions against recent orders or a small pilot."]
    else:
        adjustment = f"Reduce landed unit cost by at least {reduction:g}% at the current reference price."
        steps = [
            "Request a lower landed unit cost from suppliers.",
            "If the cost cannot change, collect comparable listings at a higher price and rerun.",
        ]
    return _recovery_deliverable(
        NoViableOfferRecovery(
            headline_message="Current costs and market prices leave too little contribution to launch.",
            minimal_adjustment_required=adjustment,
            required_cogs_reduction_pct=reduction,
            actionable_next_steps=steps,
        )
    )


def _recover_exhausted_proposals(
    economics: UnitEconomicsResult, tested: list[OfferStressTestReport]
) -> FinalDeliverable:
    adjustment = "Revise the offer price, order quantity or costs, then rerun the launch checks."
    passed_stress = any(report.overall_passed for report in tested)
    if tested and not passed_stress:
        # A trapped hero is only a reference. Use both checkout paths when standalone sales are allowed.
        closest_worst_profit = max(
            min(
                scenario.net_profit_per_order
                for scenario in (
                    report.bundle_scenarios
                    if economics.single_unit_trap
                    else report.hero_scenarios + report.bundle_scenarios
                )
            )
            for report in tested
        )
        # Add a cent for display rounding and the engine's strict positive contribution rule.
        improvement = max(0.01, 0.01 - closest_worst_profit)
        adjustment = (
            f"Improve net profit by ${improvement:.2f} per order in the weakest scenario "
            "of the closest tested offer."
        )

    return _recovery_deliverable(
        NoViableOfferRecovery(
            no_profitable_price_possible=not passed_stress,
            headline_message="No proposed offer cleared the launch checks.",
            minimal_adjustment_required=adjustment,
            actionable_next_steps=[
                "Review landed costs, shipping and customer acquisition costs.",
                "Test a revised cart and promotion against the updated costs before launch.",
            ],
        ),
        economics,
    )


def run_pricing_pipeline(raw_input: PricingInput) -> FinalDeliverable:
    """Return an approved report or recovery after one proposal and at most two revisions."""
    try:
        economics = compute_unit_economics(raw_input)
    except UnviableUnitEconomicsError as error:
        return _recover_unit_economics(error)

    try:
        market = run_market_analyst(raw_input, economics)
    except (OpenAIError, ValueError, ArithmeticError) as error:
        raise PricingInferenceError("Market analysis could not be completed.") from error

    state = InternalPipelineState(
        raw_input=raw_input,
        unit_economics=economics,
        market_analysis=market,
        competitor_stats=market.competitor_stats,
    )
    all_seen_offer_ids: set[str] = set()
    tested: list[OfferStressTestReport] = []
    feedback: str | None = None

    for attempt in range(MAX_RETRIES + 1):
        state.retry_count = attempt
        try:
            batch = run_offer_architect(
                raw_input=raw_input,
                unit_economics=economics,
                market_analysis=market,
                revision_feedback=feedback,
            )
        except (OpenAIError, ValueError, ArithmeticError) as error:
            if attempt == MAX_RETRIES:
                raise PricingInferenceError("Offer proposals could not be completed.") from error
            feedback = (
                "Return a valid candidate batch using the requested prices, quantities and checkout rules."
                + (f" Previous revision feedback: {feedback}" if feedback else "")
            )
            continue

        state.offer_candidates = batch
        all_seen_offer_ids.update(candidate.offer_id for candidate in batch.candidates)
        eligible, rejected = batch.partition_candidates(economics)
        reasons = [
            f"{candidate.offer_id} (hero ${candidate.hero_unit_price:.2f}, "
            f"{candidate.bundle_units} units at ${candidate.bundle_price:.2f}): "
            + ", ".join(violations)
            for candidate, violations in rejected
        ]
        state.rejected_candidates_log.extend(reasons)
        state.all_candidates_failed_economics = not eligible
        try:
            state.stress_tests = [run_stress_test(offer, raw_input, economics) for offer in eligible]
        except (ArithmeticError, ValueError) as error:
            raise PricingInferenceError("Offer economics could not be evaluated.") from error
        tested.extend(state.stress_tests)
        if not eligible:
            feedback = "Revise the proposals to clear the economics checks. " + " | ".join(reasons)
            continue

        try:
            decision = run_pricing_judge(
                unit_economics=economics,
                market_analysis=market,
                offer_candidates=batch,
                stress_tests=state.stress_tests,
            )
        except (OpenAIError, ValueError, ArithmeticError) as error:
            if attempt == MAX_RETRIES:
                raise PricingInferenceError("Offer review could not be completed.") from error
            feedback = "Submit offers that can be assessed against the launch checks."
            continue
        state.judge_verdict = decision

        passing_reports = {
            report.offer_id: report for report in state.stress_tests if report.overall_passed
        }
        approved_offer = next(
            (offer for offer in eligible if offer.offer_id == decision.selected_offer_id), None
        )
        if decision.approved and approved_offer and approved_offer.offer_id in passing_reports:
            try:
                return run_report_writer(
                    raw_input=raw_input,
                    unit_economics=economics,
                    market_analysis=market,
                    approved_offer=approved_offer,
                    approved_stress_report=passing_reports[approved_offer.offer_id],
                    judge_verdict=decision,
                    rejected_offer_ids=sorted(all_seen_offer_ids - {approved_offer.offer_id}),
                )
            except (OpenAIError, ValueError, ArithmeticError) as error:
                raise PricingInferenceError("The pricing report could not be completed.") from error

        feedback = decision.revision_feedback_for_architect or "Propose an offer that clears the launch checks."

    state.revisions_exhausted = True
    return _recover_exhausted_proposals(economics, tested)
