from typing import List, Optional

from agents.pricing_judge import run_pricing_judge
from agents.report_writer import run_report_writer
from schemas import (
    CandidateOffer,
    FinalDeliverable,
    InternalPipelineState,
    JudgeDecision,
    MarketAnalysisOutput,
    OfferArchitectOutput,
    OfferStressTestReport,
    PricingInput,
    UnitEconomicsResult,
)

# Imports from Member 1 and Member 2 modules (with stub fallbacks so Member 3 tests
# can import and mock orchestrator.py before Member 1/2 commit their files)
try:
    from engines.unit_economics import compute_unit_economics
except ImportError:  # pragma: no cover
    def compute_unit_economics(raw_input: PricingInput) -> UnitEconomicsResult:
        raise NotImplementedError("Member 1: engines/unit_economics.py not yet implemented.")

try:
    from engines.stress_test import run_stress_test
except ImportError:  # pragma: no cover
    def run_stress_test(
        raw_input: PricingInput,
        unit_economics: UnitEconomicsResult,
        offer_candidates: OfferArchitectOutput,
    ) -> List[OfferStressTestReport]:
        raise NotImplementedError("Member 1: engines/stress_test.py not yet implemented.")

try:
    from agents.market_analyst import run_market_analyst
except ImportError:  # pragma: no cover
    def run_market_analyst(
        raw_input: PricingInput,
        unit_economics: UnitEconomicsResult,
    ) -> MarketAnalysisOutput:
        raise NotImplementedError("Member 2: agents/market_analyst.py not yet implemented.")

try:
    from agents.offer_architect import run_offer_architect
except ImportError:  # pragma: no cover
    def run_offer_architect(
        raw_input: PricingInput,
        unit_economics: UnitEconomicsResult,
        market_analysis: MarketAnalysisOutput,
        revision_feedback: Optional[str] = None,
    ) -> OfferArchitectOutput:
        raise NotImplementedError("Member 2: agents/offer_architect.py not yet implemented.")


MAX_RETRIES = 2  # NFR-04: 1 initial attempt + up to 2 revision loops = 3 passes max


def _select_fallback_offer(
    candidates: List[CandidateOffer],
    stress_tests: List[OfferStressTestReport],
) -> tuple[CandidateOffer, OfferStressTestReport]:
    """
    If all 3 attempts fail stress testing, select the candidate with the best
    worst-case net profit so the founder still receives an actionable report
    with an explicit 0% discount guardrail warning instead of a crash.
    """
    report_map = {r.offer_id: r for r in stress_tests}

    def _score(candidate: CandidateOffer) -> float:
        report = report_map.get(candidate.offer_id)
        if not report:
            return float("-inf")
        all_scenarios = report.bundle_scenarios or report.hero_scenarios
        if not all_scenarios:
            return report.max_safe_discount_pct
        return min(s.net_profit_per_order for s in all_scenarios)

    best_candidate = max(candidates, key=_score)
    best_report = report_map.get(
        best_candidate.offer_id,
        OfferStressTestReport(
            offer_id=best_candidate.offer_id,
            hero_scenarios=[],
            bundle_scenarios=[],
            max_safe_discount_pct=0.0,
            overall_passed=False,
        ),
    )
    return best_candidate, best_report


def run_pricing_pipeline(raw_input: PricingInput) -> FinalDeliverable:
    """
    Executes the 6-step hybrid pricing pipeline:
      1. Deterministic Code Engine #1 (Unit Economics & Single-Unit Trap)
      2. LLM Agent #1 (Market & Consumer Analyst)
      3-5. Bounded Revision Loop (max 2 retries):
           - LLM Agent #2 (Offer & Merchandising Architect)
           - Deterministic Code Engine #2 (3-Scenario Stress Test)
           - LLM Agent #3 (Chief Pricing Judge)
      6. LLM Agent #4 (Executive Report Synthesizer with NFR-01 masking)
    """
    # Step 1: Deterministic Unit Economics
    unit_economics = compute_unit_economics(raw_input)
    state = InternalPipelineState(
        raw_input=raw_input,
        unit_economics=unit_economics,
    )

    # Step 2: Market & Consumer Analysis
    state.market_analysis = run_market_analyst(raw_input, unit_economics)

    all_seen_offer_ids: set[str] = set()
    revision_feedback: Optional[str] = None

    # Steps 3–5: Bounded Adjudication Loop (1 initial + MAX_RETRIES=2 retries)
    for attempt in range(MAX_RETRIES + 1):
        state.retry_count = min(attempt, MAX_RETRIES)

        state.offer_candidates = run_offer_architect(
            raw_input=raw_input,
            unit_economics=unit_economics,
            market_analysis=state.market_analysis,
            revision_feedback=revision_feedback,
        )
        for c in state.offer_candidates.candidates:
            all_seen_offer_ids.add(c.offer_id)

        state.stress_tests = run_stress_test(
            raw_input=raw_input,
            unit_economics=unit_economics,
            offer_candidates=state.offer_candidates,
        )

        state.judge_verdict = run_pricing_judge(
            unit_economics=unit_economics,
            market_analysis=state.market_analysis,
            offer_candidates=state.offer_candidates,
            stress_tests=state.stress_tests,
        )

        if state.judge_verdict.approved and state.judge_verdict.selected_offer_id:
            break

        revision_feedback = state.judge_verdict.revision_feedback_for_architect

    assert state.offer_candidates is not None
    assert state.judge_verdict is not None

    # Resolve winning offer (or deterministic fallback if all 3 passes failed)
    candidates_by_id = {c.offer_id: c for c in state.offer_candidates.candidates}
    reports_by_id = {r.offer_id: r for r in state.stress_tests}

    if (
        state.judge_verdict.approved
        and state.judge_verdict.selected_offer_id in candidates_by_id
        and state.judge_verdict.selected_offer_id in reports_by_id
    ):
        winning_id = state.judge_verdict.selected_offer_id
        approved_offer = candidates_by_id[winning_id]
        approved_report = reports_by_id[winning_id]
        final_verdict = state.judge_verdict
    else:
        approved_offer, approved_report = _select_fallback_offer(
            state.offer_candidates.candidates,
            state.stress_tests,
        )
        final_verdict = JudgeDecision(
            approved=False,
            selected_offer_id=approved_offer.offer_id,
            revision_feedback_for_architect=None,
            launch_tactic_name="Strict Full-Price Launch (Zero-Discount Guardrail)",
            approved_max_discount_ceiling_pct=0.0,
            judge_reasoning=(
                "Unit economics remain tight across stress-test scenarios after maximum revisions. "
                "Enforcing strict full-price discipline with zero promotional discounting."
            ),
        )

    rejected_ids = [oid for oid in all_seen_offer_ids if oid != approved_offer.offer_id]

    # Step 6: Masked Executive Deliverable Synthesis (NFR-01)
    deliverable = run_report_writer(
        raw_input=raw_input,
        unit_economics=unit_economics,
        market_analysis=state.market_analysis,
        approved_offer=approved_offer,
        approved_stress_report=approved_report,
        judge_verdict=final_verdict,
        rejected_offer_ids=rejected_ids,
    )

    # Extra fallback guardrail notice if the pipeline exhausted all retries without full pass
    if not final_verdict.approved:
        deliverable = deliverable.model_copy(
            update={
                "decision_3_rulebook": deliverable.decision_3_rulebook.model_copy(
                    update={
                        "hard_max_discount_ceiling": "0% (Strict Full-Price Guardrail)",
                        "guardrail_warning": (
                            "Tight unit economics: paid traffic orders cannot absorb promotional discounts "
                            "or ad-cost spikes at current COGS/CAC. Launch at full price only or lower CAC."
                        ),
                    }
                )
            }
        )

    return deliverable
