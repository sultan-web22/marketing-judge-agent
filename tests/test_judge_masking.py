from unittest.mock import MagicMock, patch
import pytest

from schemas import (
    Decision1HeroPrice,
    Decision2PrimaryBundle,
    Decision3LaunchRulebook,
    FinalDeliverable,
    JudgeDecision,
    StressTestTableRow,
)

# Forbidden internal variable names and raw formula artifacts (NFR-01 / VTR-05)
FORBIDDEN_INTERNAL_TOKENS = [
    "single_unit_trap",
    "minimum_viable_cart_aov",
    "survival_floor_price",
    "vw_too_cheap",
    "vw_bargain",
    "vw_getting_expensive",
    "vw_too_expensive",
    "offer_trap_violator",
    "0.029",
    "applied_return_rate",
    "applied_cac",
]


# ==============================================================================
# VTR-03: FLOOR & TRAP INVARIANT ASSERTIONS (Agent #3 - Pricing Judge)
# ==============================================================================

def test_judge_rejects_candidates_violating_floor_or_trap(
    trapped_consumable_unit_econ,
    trapped_consumable_market,
    valid_and_invalid_candidates,
    mixed_stress_test_reports,
):
    """
    VTR-03 / NFR-03: Judge must never approve an offer whose hero price is below
    survival_floor_price or whose bundle price is below minimum_viable_cart_aov
    when single_unit_trap is True.
    """
    from agents.pricing_judge import run_pricing_judge

    # Simulate an LLM attempting to approve the illegal offer ("offer_trap_violator")
    hallucinated_llm_verdict = JudgeDecision(
        approved=True,
        selected_offer_id="offer_trap_violator",
        revision_feedback_for_architect=None,
        launch_tactic_name="Penetration Launch",
        approved_max_discount_ceiling_pct=0.20,
        judge_reasoning="Looks cheap and attractive.",
    )

    with patch("agents.pricing_judge._invoke_judge_llm", return_value=hallucinated_llm_verdict):
        verdict = run_pricing_judge(
            unit_economics=trapped_consumable_unit_econ,
            market_analysis=trapped_consumable_market,
            offer_candidates=valid_and_invalid_candidates,
            stress_tests=mixed_stress_test_reports,
        )

    assert verdict.selected_offer_id != "offer_trap_violator"
    if verdict.approved:
        assert verdict.selected_offer_id == "offer_approved_3pack"
        assert verdict.approved_max_discount_ceiling_pct <= 0.18


def test_judge_triggers_revision_when_all_candidates_fail(
    trapped_consumable_unit_econ,
    trapped_consumable_market,
    valid_and_invalid_candidates,
    failing_stress_test_reports,
):
    """
    FR-12: When every candidate fails stress-testing, Judge must return approved=False
    and populate actionable revision_feedback_for_architect.
    """
    from agents.pricing_judge import run_pricing_judge

    mock_verdict = JudgeDecision(
        approved=False,
        selected_offer_id=None,
        revision_feedback_for_architect="Increase 3-pack bundle price above $38.00 to survive +30% Ad-Spike.",
        launch_tactic_name="Pending Revision",
        approved_max_discount_ceiling_pct=0.0,
        judge_reasoning="All candidate offers turned unprofitable under stress testing.",
    )

    with patch("agents.pricing_judge._invoke_judge_llm", return_value=mock_verdict):
        verdict = run_pricing_judge(
            unit_economics=trapped_consumable_unit_econ,
            market_analysis=trapped_consumable_market,
            offer_candidates=valid_and_invalid_candidates,
            stress_tests=failing_stress_test_reports,
        )

    assert verdict.approved is False
    assert verdict.selected_offer_id is None
    assert verdict.revision_feedback_for_architect
    assert len(verdict.revision_feedback_for_architect.strip()) > 10


# ==============================================================================
# VTR-04: BOUNDED RETRY TERMINATION TEST (orchestrator.py)
# ==============================================================================

def test_orchestrator_halts_after_max_two_retries(
    trapped_consumable_input,
    trapped_consumable_unit_econ,
    trapped_consumable_market,
    valid_and_invalid_candidates,
    failing_stress_test_reports,
):
    """
    VTR-04 / NFR-04: Consecutive stress-test failures must terminate cleanly
    at retry_count == 2 (1 initial attempt + 2 retries = 3 architect calls max).
    """
    from orchestrator import run_pricing_pipeline

    mock_architect = MagicMock(return_value=valid_and_invalid_candidates)
    mock_stress = MagicMock(return_value=failing_stress_test_reports)
    mock_judge = MagicMock(
        return_value=JudgeDecision(
            approved=False,
            selected_offer_id=None,
            revision_feedback_for_architect="Bundle margin still negative under Ad-Spike.",
            launch_tactic_name="Full-Price Skimming",
            approved_max_discount_ceiling_pct=0.0,
            judge_reasoning="Failed all stress-test scenarios.",
        )
    )

    clean_deliverable = FinalDeliverable(
        decision_1_hero=Decision1HeroPrice(
            retail_price_formatted="$17.99",
            price_ending_strategy="Charm ending (.99)",
            per_use_value_framing="$1.12 per serving",
        ),
        decision_2_bundle=Decision2PrimaryBundle(
            is_mandatory_default=True,
            bundle_title="3-Bottle Cold Brew Starter Pack",
            bundle_price_formatted="$44.99",
            free_shipping_threshold_formatted="$40.00",
            bnpl_recommendation="Not recommended below $75 cart value.",
        ),
        decision_3_rulebook=Decision3LaunchRulebook(
            launch_pricing_tactic="Full-Price Skimming",
            hard_max_discount_ceiling="0% (Strict Full-Price Guardrail)",
            guardrail_warning="Paid acquisition margins are tight; avoid blanket promo codes.",
        ),
        executive_summary="Lead with the 3-Bottle Starter Pack at $44.99 to protect paid acquisition margins.",
        unit_economics_health_summary="Multi-unit orders generate positive contribution after shipping and acquisition.",
        single_unit_warning_callout="Single-bottle paid orders lose money after shipping and ad costs; default to the 3-pack.",
        competitor_positioning_summary="Positioned in Mid-Tier specialty coffee against Wand Bear and Blue Bottle.",
        stress_test_matrix=[
            StressTestTableRow(
                scenario_label="Base Case",
                net_profit_formatted="$8.84",
                net_margin_formatted="19.6%",
                status_badge="PASS",
            )
        ],
        merchandising_checklist=[
            "Set 3-Bottle Starter Pack as the default selected variant on the PDP.",
            "Set free shipping bar at $40.00.",
        ],
        assumed_benchmarks_disclosure=[],
    )

    with (
        patch("orchestrator.compute_unit_economics", return_value=trapped_consumable_unit_econ),
        patch("orchestrator.run_market_analyst", return_value=trapped_consumable_market),
        patch("orchestrator.run_offer_architect", mock_architect),
        patch("orchestrator.run_stress_test", mock_stress),
        patch("orchestrator.run_pricing_judge", mock_judge),
        patch("orchestrator.run_report_writer", return_value=clean_deliverable),
    ):
        result = run_pricing_pipeline(trapped_consumable_input)

    assert isinstance(result, FinalDeliverable)
    assert mock_architect.call_count == 3  # 1 initial + max 2 retries
    assert mock_judge.call_count == 3


# ==============================================================================
# VTR-05: INFORMATION MASKING LEAK TESTS (Agent #4 - Report Writer)
# ==============================================================================

def test_report_writer_masks_all_internal_variables(
    trapped_consumable_input,
    trapped_consumable_unit_econ,
    trapped_consumable_market,
    valid_and_invalid_candidates,
    mixed_stress_test_reports,
):
    """
    VTR-05 / NFR-01: Serialized FinalDeliverable must never expose internal state
    variable names, raw Van Westendorp field keys, or rejected offer IDs.
    """
    from agents.report_writer import run_report_writer

    approved_offer = valid_and_invalid_candidates.candidates[1]
    approved_report = mixed_stress_test_reports[1]
    verdict = JudgeDecision(
        approved=True,
        selected_offer_id="offer_approved_3pack",
        revision_feedback_for_architect=None,
        launch_tactic_name="Full-Price Skimming with Bundle Default",
        approved_max_discount_ceiling_pct=0.15,
        judge_reasoning="3-pack passes all three stress-test scenarios cleanly.",
    )

    # Simulate an LLM leaking raw variable names into its draft text
    leaky_llm_draft = FinalDeliverable(
        decision_1_hero=Decision1HeroPrice(
            retail_price_formatted="$17.99",
            price_ending_strategy="Charm ending (.99)",
            per_use_value_framing="$1.12 per serving",
        ),
        decision_2_bundle=Decision2PrimaryBundle(
            is_mandatory_default=True,
            bundle_title="3-Bottle Cold Brew Starter Pack",
            bundle_price_formatted="$44.99",
            free_shipping_threshold_formatted="$40.00",
            bnpl_recommendation="Disable BNPL for carts under $75.",
        ),
        decision_3_rulebook=Decision3LaunchRulebook(
            launch_pricing_tactic="Full-Price Skimming with Bundle Default",
            hard_max_discount_ceiling="15%",
            guardrail_warning="Never discount beyond 15% on paid social traffic.",
        ),
        executive_summary="Because single_unit_trap is True and survival_floor_price is $16.50, sell the 3-pack.",
        unit_economics_health_summary="Cart must clear minimum_viable_cart_aov of $34.00 after 0.029 fees.",
        single_unit_warning_callout="Warning: single_unit_trap triggered; offer_trap_violator was rejected.",
        competitor_positioning_summary="Priced between vw_too_cheap ($16.51) and vw_too_expensive ($24.00).",
        stress_test_matrix=[
            StressTestTableRow(
                scenario_label="Base Case",
                net_profit_formatted="$8.84",
                net_margin_formatted="19.6%",
                status_badge="PASS",
            )
        ],
        merchandising_checklist=["Highlight $1.12 per serving on product page."],
        assumed_benchmarks_disclosure=[],
    )

    with patch("agents.report_writer._invoke_report_llm", return_value=leaky_llm_draft):
        final_output = run_report_writer(
            raw_input=trapped_consumable_input,
            unit_economics=trapped_consumable_unit_econ,
            market_analysis=trapped_consumable_market,
            approved_offer=approved_offer,
            approved_stress_report=approved_report,
            judge_verdict=verdict,
        )

    serialized = final_output.model_dump_json()
    for token in FORBIDDEN_INTERNAL_TOKENS:
        assert token not in serialized, f"Leaked internal token in FinalDeliverable: {token}"
