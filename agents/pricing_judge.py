import json
from typing import List

from agents.llm_client import call_structured_llm
from schemas import (
    CandidateOffer,
    JudgeDecision,
    MarketAnalysisOutput,
    OfferArchitectOutput,
    OfferStressTestReport,
    UnitEconomicsResult,
)

JUDGE_SYSTEM_PROMPT = """You are the Chief Pricing Judge for early-stage B2C/DTC brands.
Evaluate candidate pricing offers against unit-economics floors, willingness-to-pay ceilings, and 3-scenario stress tests.

STRICT RULES:
1. You may ONLY approve a candidate offer that appears in `eligible_offers` (meaning it passed all stress tests and cleared all price floors).
2. If `eligible_offers` is empty, you MUST set `approved = false`, `selected_offer_id = null`, and write specific, actionable `revision_feedback_for_architect` detailing exact dollar or bundle-size adjustments needed.
3. Never set `approved_max_discount_ceiling_pct` higher than the winning offer's `max_safe_discount_pct`.
4. Choose a clear `launch_tactic_name` (e.g., "Full-Price Skimming", "Bundle-First Penetration", or "Controlled Welcome Code Launch").
"""


def _filter_eligible_offers(
    unit_economics: UnitEconomicsResult,
    offer_candidates: OfferArchitectOutput,
    stress_tests: List[OfferStressTestReport],
) -> tuple[list[tuple[CandidateOffer, OfferStressTestReport]], list[str]]:
    """Deterministically enforces NFR-03 floor and trap constraints before LLM adjudication."""
    report_by_id = {report.offer_id: report for report in stress_tests}
    eligible: list[tuple[CandidateOffer, OfferStressTestReport]] = []
    rejection_reasons: list[str] = []

    for candidate in offer_candidates.candidates:
        report = report_by_id.get(candidate.offer_id)
        if report is None:
            rejection_reasons.append(f"{candidate.offer_id}: missing stress-test report.")
            continue

        if candidate.hero_unit_price < unit_economics.survival_floor_price:
            rejection_reasons.append(
                f"{candidate.offer_id}: hero price ${candidate.hero_unit_price:.2f} is below "
                f"survival floor ${unit_economics.survival_floor_price:.2f}."
            )
            continue

        if (
            unit_economics.single_unit_trap
            and candidate.bundle_price < unit_economics.minimum_viable_cart_aov
        ):
            rejection_reasons.append(
                f"{candidate.offer_id}: bundle price ${candidate.bundle_price:.2f} is below "
                f"minimum viable cart AOV ${unit_economics.minimum_viable_cart_aov:.2f}."
            )
            continue

        if not report.overall_passed:
            failed_names = [
                s.scenario.value
                for s in (report.hero_scenarios + report.bundle_scenarios)
                if not s.passed
            ]
            rejection_reasons.append(
                f"{candidate.offer_id}: failed stress-test scenarios ({', '.join(set(failed_names)) or 'overall_passed=False'})."
            )
            continue

        eligible.append((candidate, report))

    return eligible, rejection_reasons


def _invoke_judge_llm(system_prompt: str, user_payload: str) -> JudgeDecision:
    return call_structured_llm(system_prompt, user_payload, JudgeDecision)


def run_pricing_judge(
    unit_economics: UnitEconomicsResult,
    market_analysis: MarketAnalysisOutput,
    offer_candidates: OfferArchitectOutput,
    stress_tests: List[OfferStressTestReport],
) -> JudgeDecision:
    """Agent #3 entry point: adjudicates candidate offers and enforces hard guardrails."""
    eligible, rejection_reasons = _filter_eligible_offers(
        unit_economics, offer_candidates, stress_tests
    )

    payload = {
        "unit_economics": unit_economics.model_dump(),
        "market_analysis": market_analysis.model_dump(),
        "eligible_offers": [
            {
                "candidate": c.model_dump(),
                "stress_test": r.model_dump(),
            }
            for c, r in eligible
        ],
        "disqualified_offers_summary": rejection_reasons,
    }

    decision = _invoke_judge_llm(JUDGE_SYSTEM_PROMPT, json.dumps(payload, indent=2))

    # --- Deterministic Post-LLM Guardrail Enforcement (VTR-03 / NFR-03) ---
    if not eligible:
        feedback = decision.revision_feedback_for_architect or ""
        if not feedback.strip():
            feedback = "All candidates failed viability checks: " + " ".join(rejection_reasons)
        return JudgeDecision(
            approved=False,
            selected_offer_id=None,
            revision_feedback_for_architect=feedback,
            launch_tactic_name=decision.launch_tactic_name or "Pending Revision",
            approved_max_discount_ceiling_pct=0.0,
            judge_reasoning=decision.judge_reasoning
            or "No candidate offer satisfied both floor constraints and stress-test profitability.",
        )

    eligible_map = {c.offer_id: (c, r) for c, r in eligible}

    # If the LLM selected an ineligible or non-existent offer_id, snap to the top eligible offer
    if not decision.approved or decision.selected_offer_id not in eligible_map:
        best_candidate, best_report = max(
            eligible,
            key=lambda pair: pair[1].max_safe_discount_pct,
        )
        return JudgeDecision(
            approved=True,
            selected_offer_id=best_candidate.offer_id,
            revision_feedback_for_architect=None,
            launch_tactic_name=decision.launch_tactic_name or "Full-Price Skimming",
            approved_max_discount_ceiling_pct=min(
                decision.approved_max_discount_ceiling_pct or best_report.max_safe_discount_pct,
                best_report.max_safe_discount_pct,
            ),
            judge_reasoning=decision.judge_reasoning,
        )

    _, chosen_report = eligible_map[decision.selected_offer_id]
    clamped_discount = min(
        decision.approved_max_discount_ceiling_pct,
        chosen_report.max_safe_discount_pct,
    )

    return decision.model_copy(
        update={
            "approved": True,
            "revision_feedback_for_architect": None,
            "approved_max_discount_ceiling_pct": clamped_discount,
        }
    )
