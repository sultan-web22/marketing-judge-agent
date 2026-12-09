import json
import re
from typing import Any

from agents.llm_client import call_structured_llm
from schemas import (
    CandidateOffer,
    Decision1HeroPrice,
    Decision2PrimaryBundle,
    Decision3LaunchRulebook,
    FinalDeliverable,
    JudgeDecision,
    MarketAnalysisOutput,
    OfferStressTestReport,
    PricingInput,
    StressTestTableRow,
    UnitEconomicsResult,
)

REPORT_SYSTEM_PROMPT = """You are an Executive Pricing Strategist writing a launch-ready pricing report for an early-stage B2C/DTC founder.

STRICT MASKING RULES (CRITICAL):
- NEVER mention internal system variable names or field keys (such as single_unit_trap, minimum_viable_cart_aov, survival_floor_price, vw_too_cheap, vw_bargain, vw_getting_expensive, vw_too_expensive, applied_cac, applied_return_rate, or offer IDs).
- NEVER show raw fee percentages like 2.9% or 0.029, intermediate equations, or rejected candidate offers.
- Write in crisp, plain founder English focused on concrete launch actions, margins, and customer psychology.
"""

# Exact internal tokens + patterns blocked by VTR-05 / NFR-01
_FORBIDDEN_SUBSTRINGS = [
    "single_unit_trap",
    "minimum_viable_cart_aov",
    "survival_floor_price",
    "vw_too_cheap",
    "vw_bargain",
    "vw_getting_expensive",
    "vw_too_expensive",
    "applied_return_rate",
    "applied_cac",
    "0.029",
]


def _sanitize_text(text: str, extra_forbidden_ids: list[str]) -> str:
    """Strips any accidental internal variable names or offer IDs from prose fields."""
    cleaned = text
    for token in _FORBIDDEN_SUBSTRINGS + extra_forbidden_ids:
        if token:
            cleaned = re.sub(re.escape(token), "[redacted]", cleaned, flags=re.IGNORECASE)
    # Also scrub any snake_case identifiers that look like internal schema keys (e.g., offer_*)
    cleaned = re.sub(r"\boffer_[a-zA-Z0-9_]+\b", "selected offer", cleaned)
    return cleaned


def _sanitize_structure(obj: Any, extra_forbidden_ids: list[str]) -> Any:
    if isinstance(obj, str):
        return _sanitize_text(obj, extra_forbidden_ids)
    if isinstance(obj, list):
        return [_sanitize_structure(item, extra_forbidden_ids) for item in obj]
    if isinstance(obj, dict):
        return {k: _sanitize_structure(v, extra_forbidden_ids) for k, v in obj.items()}
    return obj


def _build_deterministic_stress_matrix(
    unit_economics: UnitEconomicsResult,
    approved_stress_report: OfferStressTestReport,
) -> list[StressTestTableRow]:
    """Builds the 3-Scenario Stress-Test table deterministically from Code Engine #2 (NFR-02)."""
    scenarios = (
        approved_stress_report.bundle_scenarios
        if unit_economics.single_unit_trap and approved_stress_report.bundle_scenarios
        else approved_stress_report.hero_scenarios or approved_stress_report.bundle_scenarios
    )

    rows: list[StressTestTableRow] = []
    for s in scenarios:
        rows.append(
            StressTestTableRow(
                scenario_label=s.scenario.value,
                net_profit_formatted=f"${s.net_profit_per_order:,.2f}",
                net_margin_formatted=f"{s.net_margin_pct * 100:.1f}%",
                status_badge="PASS" if s.passed else "FAIL",
            )
        )
    return rows


def _invoke_report_llm(system_prompt: str, user_payload: str) -> FinalDeliverable:
    return call_structured_llm(system_prompt, user_payload, FinalDeliverable)


def run_report_writer(
    raw_input: PricingInput,
    unit_economics: UnitEconomicsResult,
    market_analysis: MarketAnalysisOutput,
    approved_offer: CandidateOffer,
    approved_stress_report: OfferStressTestReport,
    judge_verdict: JudgeDecision,
    rejected_offer_ids: list[str] | None = None,
) -> FinalDeliverable:
    """Agent #4 entry point: synthesizes masked, founder-ready FinalDeliverable."""
    bnpl_text = (
        "Enable Shop Pay / Klarna / Afterpay installments (cart exceeds $75 threshold)."
        if approved_offer.enable_bnpl or approved_offer.bundle_price >= 75.0
        else "Keep checkout streamlined without BNPL badges (primary cart is under $75)."
    )

    max_discount_pct_display = f"{judge_verdict.approved_max_discount_ceiling_pct * 100:.0f}%"

    # Pre-compute deterministic decision structures so currency and flags never drift
    locked_d1 = Decision1HeroPrice(
        retail_price_formatted=f"${approved_offer.hero_unit_price:,.2f}",
        price_ending_strategy=approved_offer.ending_style,
        per_use_value_framing=approved_offer.per_use_framing,
    )
    locked_d2 = Decision2PrimaryBundle(
        is_mandatory_default=unit_economics.single_unit_trap,
        bundle_title=approved_offer.bundle_name,
        bundle_price_formatted=f"${approved_offer.bundle_price:,.2f}",
        free_shipping_threshold_formatted=f"${approved_offer.free_shipping_threshold:,.2f}",
        bnpl_recommendation=bnpl_text,
    )
    locked_matrix = _build_deterministic_stress_matrix(unit_economics, approved_stress_report)

    # Pass plain-English context (never raw internal field names) to the LLM
    sanitized_context = {
        "product_name": raw_input.product_name,
        "category": raw_input.category.value,
        "recommended_market_tier": market_analysis.recommended_tier.value,
        "competitor_price_range": f"${market_analysis.competitor_price_min:,.2f} - ${market_analysis.competitor_price_max:,.2f}",
        "in_middle_dead_zone": market_analysis.in_middle_dead_zone,
        "dead_zone_context": market_analysis.dead_zone_reasoning,
        "positioning_notes": market_analysis.strategic_positioning_notes,
        "single_unit_unprofitable_on_paid_ads": unit_economics.single_unit_trap,
        "bundle_units": approved_offer.bundle_units,
        "merchandising_rationale": approved_offer.merchandising_rationale,
        "launch_tactic": judge_verdict.launch_tactic_name,
        "max_safe_discount": max_discount_pct_display,
        "judge_rationale": judge_verdict.judge_reasoning,
        "stress_test_rows": [r.model_dump() for r in locked_matrix],
        "assumed_benchmarks": unit_economics.assumed_defaults_notes,
    }

    draft = _invoke_report_llm(REPORT_SYSTEM_PROMPT, json.dumps(sanitized_context, indent=2))

    # Deterministically enforce locked decisions, table rows, and warning presence
    merged = draft.model_copy(
        update={
            "decision_1_hero": locked_d1,
            "decision_2_bundle": locked_d2,
            "decision_3_rulebook": Decision3LaunchRulebook(
                launch_pricing_tactic=judge_verdict.launch_tactic_name,
                hard_max_discount_ceiling=max_discount_pct_display,
                guardrail_warning=draft.decision_3_rulebook.guardrail_warning,
            ),
            "stress_test_matrix": locked_matrix,
            "single_unit_warning_callout": (
                draft.single_unit_warning_callout
                or "Single-unit paid orders lose money after shipping and acquisition costs; lead with the multi-pack bundle as your default offer."
                if unit_economics.single_unit_trap
                else None
            ),
            "assumed_benchmarks_disclosure": list(unit_economics.assumed_defaults_notes),
        }
    )

    forbidden_ids = [approved_offer.offer_id, *(rejected_offer_ids or [])]
    cleaned_dict = _sanitize_structure(merged.model_dump(), forbidden_ids)
    return FinalDeliverable.model_validate(cleaned_dict)
