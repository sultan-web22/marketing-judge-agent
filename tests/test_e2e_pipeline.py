import os
import time
from unittest.mock import patch
import pytest

from orchestrator import run_pricing_pipeline
from schemas import (
    CandidateOffer,
    Decision1HeroPrice,
    Decision2PrimaryBundle,
    Decision3LaunchRulebook,
    FinalDeliverable,
    JudgeDecision,
    MarketAnalysisOutput,
    MarketTier,
    OfferArchitectOutput,
    OfferStressTestReport,
    ScenarioName,
    ScenarioResult,
    StressTestTableRow,
    UnitEconomicsResult,
    VanWestendorpBands,
)
from tests.test_judge_masking import FORBIDDEN_INTERNAL_TOKENS


def _assert_clean_deliverable(deliverable: FinalDeliverable, expect_mandatory_bundle: bool) -> None:
    assert isinstance(deliverable, FinalDeliverable)
    assert deliverable.decision_1_hero.retail_price_formatted.startswith("$")
    assert deliverable.decision_2_bundle.is_mandatory_default is expect_mandatory_bundle
    assert deliverable.decision_2_bundle.bundle_price_formatted.startswith("$")
    assert deliverable.decision_3_rulebook.hard_max_discount_ceiling.endswith("%")
    assert len(deliverable.stress_test_matrix) >= 1
    assert len(deliverable.merchandising_checklist) >= 1

    serialized = deliverable.model_dump_json()
    for token in FORBIDDEN_INTERNAL_TOKENS:
        assert token not in serialized, f"Leaked internal token in E2E output: {token}"


def test_e2e_trapped_consumable_archetype(
    trapped_consumable_input,
    trapped_consumable_unit_econ,
    trapped_consumable_market,
    valid_and_invalid_candidates,
    mixed_stress_test_reports,
):
    """VTR-06 (Archetype 1): Trapped Consumable enforces mandatory bundle default."""
    mock_judge_llm = JudgeDecision(
        approved=True,
        selected_offer_id="offer_approved_3pack",
        revision_feedback_for_architect=None,
        launch_tactic_name="Bundle-First Penetration",
        approved_max_discount_ceiling_pct=0.15,
        judge_reasoning="3-pack clears shipping and CAC hurdles across all scenarios.",
    )
    mock_report_llm = FinalDeliverable(
        decision_1_hero=Decision1HeroPrice(
            retail_price_formatted="$17.99",
            price_ending_strategy="charm_99",
            per_use_value_framing="$1.12 per 8oz serving",
        ),
        decision_2_bundle=Decision2PrimaryBundle(
            is_mandatory_default=True,
            bundle_title="3-Bottle Cold Brew Starter Pack",
            bundle_price_formatted="$44.99",
            free_shipping_threshold_formatted="$40.00",
            bnpl_recommendation="Not needed under $75.",
        ),
        decision_3_rulebook=Decision3LaunchRulebook(
            launch_pricing_tactic="Bundle-First Penetration",
            hard_max_discount_ceiling="15%",
            guardrail_warning="Do not run sitewide discounts above 15% on paid social traffic.",
        ),
        executive_summary="Lead with the 3-Bottle Starter Pack at $44.99 to keep paid acquisition profitable.",
        unit_economics_health_summary="Multi-pack carts generate $8.84 net profit per order at baseline.",
        single_unit_warning_callout="Single-bottle paid orders are unprofitable after shipping and ad spend.",
        competitor_positioning_summary="Positioned cleanly inside the Mid-Tier specialty concentrate corridor.",
        stress_test_matrix=[
            StressTestTableRow(
                scenario_label="Base Case",
                net_profit_formatted="$8.84",
                net_margin_formatted="19.6%",
                status_badge="PASS",
            )
        ],
        merchandising_checklist=["Make the 3-Bottle Starter Pack the default PDP selection."],
        assumed_benchmarks_disclosure=[],
    )

    start = time.perf_counter()
    with (
        patch("orchestrator.compute_unit_economics", return_value=trapped_consumable_unit_econ),
        patch("orchestrator.run_market_analyst", return_value=trapped_consumable_market),
        patch("orchestrator.run_offer_architect", return_value=valid_and_invalid_candidates),
        patch("orchestrator.run_stress_test", return_value=mixed_stress_test_reports),
        patch("agents.pricing_judge._invoke_judge_llm", return_value=mock_judge_llm),
        patch("agents.report_writer._invoke_report_llm", return_value=mock_report_llm),
    ):
        result = run_pricing_pipeline(trapped_consumable_input)
    elapsed = time.perf_counter() - start

    assert elapsed < 15.0
    _assert_clean_deliverable(result, expect_mandatory_bundle=True)
    assert result.single_unit_warning_callout is not None


def test_e2e_mid_tier_skincare_zero_telemetry_archetype(
    mid_tier_skincare_input,
    mid_tier_skincare_unit_econ,
):
    """VTR-06 (Archetype 2): Zero-telemetry skincare discloses assumed benchmarks cleanly."""
    skincare_market = MarketAnalysisOutput(
        recommended_tier=MarketTier.MID_TIER,
        competitor_price_min=10.80,
        competitor_price_median=35.00,
        competitor_price_max=44.00,
        in_middle_dead_zone=False,
        dead_zone_reasoning="Fits directly in the masstige clinical serum tier.",
        van_westendorp=VanWestendorpBands(
            vw_too_cheap=33.00,
            vw_bargain=36.00,
            vw_getting_expensive=42.00,
            vw_too_expensive=48.00,
        ),
        strategic_positioning_notes="Position between Glow Recipe and Paula's Choice on barrier-repair efficacy.",
    )
    skincare_offers = OfferArchitectOutput(
        candidates=[
            CandidateOffer(
                offer_id="offer_serum_hero",
                hero_unit_price=38.00,
                ending_style="prestige_whole",
                per_use_framing="$0.63 per daily application",
                bundle_name="2-Bottle AM/PM Routine Duo",
                bundle_units=2,
                bundle_price=68.00,
                free_shipping_threshold=50.00,
                enable_bnpl=False,
                merchandising_rationale="Whole-number $38 price reinforces clinical efficacy; $50 shipping threshold drives duo upgrades.",
            ),
            CandidateOffer(
                offer_id="offer_serum_alt",
                hero_unit_price=36.00,
                ending_style="prestige_whole",
                per_use_framing="$0.60 per daily application",
                bundle_name="2-Bottle Duo",
                bundle_units=2,
                bundle_price=65.00,
                free_shipping_threshold=50.00,
                enable_bnpl=False,
                merchandising_rationale="Slightly lower entry point.",
            ),
        ]
    )
    skincare_stress = [
        OfferStressTestReport(
            offer_id="offer_serum_hero",
            hero_scenarios=[
                ScenarioResult(
                    scenario=ScenarioName.BASE_CASE,
                    effective_revenue=38.00,
                    total_variable_costs=32.10,
                    net_profit_per_order=5.90,
                    net_margin_pct=0.155,
                    break_even_roas=1.42,
                    passed=True,
                ),
                ScenarioResult(
                    scenario=ScenarioName.PROMO_CASE,
                    effective_revenue=32.30,
                    total_variable_costs=31.90,
                    net_profit_per_order=0.40,
                    net_margin_pct=0.012,
                    break_even_roas=1.03,
                    passed=True,
                ),
                ScenarioResult(
                    scenario=ScenarioName.AD_SPIKE_CASE,
                    effective_revenue=38.00,
                    total_variable_costs=37.50,
                    net_profit_per_order=0.50,
                    net_margin_pct=0.013,
                    break_even_roas=1.04,
                    passed=True,
                ),
            ],
            bundle_scenarios=[],
            max_safe_discount_pct=0.16,
            overall_passed=True,
        ),
        OfferStressTestReport(
            offer_id="offer_serum_alt",
            hero_scenarios=[],
            bundle_scenarios=[],
            max_safe_discount_pct=0.10,
            overall_passed=False,
        ),
    ]
    judge_verdict = JudgeDecision(
        approved=True,
        selected_offer_id="offer_serum_hero",
        revision_feedback_for_architect=None,
        launch_tactic_name="Full-Price Skimming with $50 Free Shipping Upsell",
        approved_max_discount_ceiling_pct=0.15,
        judge_reasoning="Single-unit $38 survives both 15% promo and +30% CAC spike.",
    )
    report_draft = FinalDeliverable(
        decision_1_hero=Decision1HeroPrice(
            retail_price_formatted="$38.00",
            price_ending_strategy="prestige_whole",
            per_use_value_framing="$0.63 per daily application",
        ),
        decision_2_bundle=Decision2PrimaryBundle(
            is_mandatory_default=False,
            bundle_title="2-Bottle AM/PM Routine Duo",
            bundle_price_formatted="$68.00",
            free_shipping_threshold_formatted="$50.00",
            bnpl_recommendation="Keep checkout clean without BNPL under $75.",
        ),
        decision_3_rulebook=Decision3LaunchRulebook(
            launch_pricing_tactic="Full-Price Skimming with $50 Free Shipping Upsell",
            hard_max_discount_ceiling="15%",
            guardrail_warning="Cap welcome codes at 15% to preserve paid acquisition headroom.",
        ),
        executive_summary="Launch the single serum at $38 with a $50 free-shipping threshold to lift shoppers into the $68 Duo.",
        unit_economics_health_summary="Healthy single-unit contribution allows profitable standalone acquisition.",
        single_unit_warning_callout=None,
        competitor_positioning_summary="Sits cleanly in the clinical masstige tier below Paula's Choice ($44).",
        stress_test_matrix=[],
        merchandising_checklist=["Add a $12-away free shipping progress bar in the slide-out cart."],
        assumed_benchmarks_disclosure=[],
    )

    with (
        patch("orchestrator.compute_unit_economics", return_value=mid_tier_skincare_unit_econ),
        patch("orchestrator.run_market_analyst", return_value=skincare_market),
        patch("orchestrator.run_offer_architect", return_value=skincare_offers),
        patch("orchestrator.run_stress_test", return_value=skincare_stress),
        patch("agents.pricing_judge._invoke_judge_llm", return_value=judge_verdict),
        patch("agents.report_writer._invoke_report_llm", return_value=report_draft),
    ):
        result = run_pricing_pipeline(mid_tier_skincare_input)

    _assert_clean_deliverable(result, expect_mandatory_bundle=False)
    assert result.single_unit_warning_callout is None
    assert len(result.assumed_benchmarks_disclosure) == 2


def test_e2e_high_ticket_durable_bnpl_archetype(high_ticket_durable_input):
    """VTR-06 (Archetype 3): High-ticket durable >$75 enables BNPL recommendation."""
    durable_econ = UnitEconomicsResult(
        applied_return_rate=0.05,
        applied_cac=38.00,
        assumed_defaults_notes=[],
        payment_gateway_fee_rate=0.029,
        survival_floor_price=96.00,
        target_retail_price_with_wholesale=147.69,
        single_unit_contribution_at_floor=2.10,
        single_unit_trap=False,
        minimum_viable_cart_aov=96.00,
        recommended_min_bundle_units=1,
    )
    durable_market = MarketAnalysisOutput(
        recommended_tier=MarketTier.MID_TIER,
        competitor_price_min=99.95,
        competitor_price_median=165.00,
        competitor_price_max=420.00,
        in_middle_dead_zone=False,
        dead_zone_reasoning="Strong value-masstige anchor against Misen ($165) and Le Creuset ($420).",
        van_westendorp=VanWestendorpBands(
            vw_too_cheap=110.00,
            vw_bargain=135.00,
            vw_getting_expensive=175.00,
            vw_too_expensive=220.00,
        ),
        strategic_positioning_notes="Frame as heirloom quality at less than half of Le Creuset pricing.",
    )
    durable_offers = OfferArchitectOutput(
        candidates=[
            CandidateOffer(
                offer_id="offer_dutch_oven_145",
                hero_unit_price=145.00,
                ending_style="prestige_whole",
                per_use_framing="$0.29 per meal over 500 cooks",
                bundle_name="Dutch Oven + Silicone Handle & Trivet Kit",
                bundle_units=1,
                bundle_price=169.00,
                free_shipping_threshold=125.00,
                enable_bnpl=True,
                merchandising_rationale="Whole number $145 signals heirloom craftsmanship; Shop Pay 4x installments reduces sticker shock.",
            ),
            CandidateOffer(
                offer_id="offer_dutch_oven_129",
                hero_unit_price=129.00,
                ending_style="prestige_whole",
                per_use_framing="$0.26 per meal",
                bundle_name="Starter Set",
                bundle_units=1,
                bundle_price=149.00,
                free_shipping_threshold=125.00,
                enable_bnpl=True,
                merchandising_rationale="Lower price option.",
            ),
        ]
    )
    durable_stress = [
        OfferStressTestReport(
            offer_id="offer_dutch_oven_145",
            hero_scenarios=[
                ScenarioResult(
                    scenario=ScenarioName.BASE_CASE,
                    effective_revenue=145.00,
                    total_variable_costs=97.45,
                    net_profit_per_order=47.55,
                    net_margin_pct=0.328,
                    break_even_roas=1.69,
                    passed=True,
                ),
                ScenarioResult(
                    scenario=ScenarioName.PROMO_CASE,
                    effective_revenue=123.25,
                    total_variable_costs=96.82,
                    net_profit_per_order=26.43,
                    net_margin_pct=0.214,
                    break_even_roas=1.39,
                    passed=True,
                ),
                ScenarioResult(
                    scenario=ScenarioName.AD_SPIKE_CASE,
                    effective_revenue=145.00,
                    total_variable_costs=108.85,
                    net_profit_per_order=36.15,
                    net_margin_pct=0.249,
                    break_even_roas=1.51,
                    passed=True,
                ),
            ],
            bundle_scenarios=[],
            max_safe_discount_pct=0.22,
            overall_passed=True,
        ),
        OfferStressTestReport(
            offer_id="offer_dutch_oven_129",
            hero_scenarios=[],
            bundle_scenarios=[],
            max_safe_discount_pct=0.14,
            overall_passed=False,
        ),
    ]
    judge_verdict = JudgeDecision(
        approved=True,
        selected_offer_id="offer_dutch_oven_145",
        revision_feedback_for_architect=None,
        launch_tactic_name="Prestige Anchor + Installment Conversion",
        approved_max_discount_ceiling_pct=0.20,
        judge_reasoning="$145 preserves 32.8% baseline net margin and absorbs Q4 CAC spikes.",
    )
    report_draft = FinalDeliverable(
        decision_1_hero=Decision1HeroPrice(
            retail_price_formatted="$145.00",
            price_ending_strategy="prestige_whole",
            per_use_value_framing="$0.29 per meal over 500 cooks",
        ),
        decision_2_bundle=Decision2PrimaryBundle(
            is_mandatory_default=False,
            bundle_title="Dutch Oven + Silicone Handle & Trivet Kit",
            bundle_price_formatted="$169.00",
            free_shipping_threshold_formatted="$125.00",
            bnpl_recommendation="Enable Shop Pay / Klarna 4x installments.",
        ),
        decision_3_rulebook=Decision3LaunchRulebook(
            launch_pricing_tactic="Prestige Anchor + Installment Conversion",
            hard_max_discount_ceiling="20%",
            guardrail_warning="Reserve 20% discounts strictly for peak seasonal events.",
        ),
        executive_summary="Price the 5.5 Qt Dutch Oven at $145 with 4x BNPL installments to capture value-masstige buyers.",
        unit_economics_health_summary="Strong $47.55 contribution per unit easily absorbs $38 CAC.",
        single_unit_warning_callout=None,
        competitor_positioning_summary="Undercuts Misen ($165) while maintaining heirloom prestige.",
        stress_test_matrix=[],
        merchandising_checklist=["Display 4x $36.25 installment callout directly below the $145 price."],
        assumed_benchmarks_disclosure=[],
    )

    with (
        patch("orchestrator.compute_unit_economics", return_value=durable_econ),
        patch("orchestrator.run_market_analyst", return_value=durable_market),
        patch("orchestrator.run_offer_architect", return_value=durable_offers),
        patch("orchestrator.run_stress_test", return_value=durable_stress),
        patch("agents.pricing_judge._invoke_judge_llm", return_value=judge_verdict),
        patch("agents.report_writer._invoke_report_llm", return_value=report_draft),
    ):
        result = run_pricing_pipeline(high_ticket_durable_input)

    _assert_clean_deliverable(result, expect_mandatory_bundle=False)
    assert "Shop Pay" in result.decision_2_bundle.bnpl_recommendation or "installments" in result.decision_2_bundle.bnpl_recommendation.lower()


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_LLM") != "1",
    reason="Set RUN_LIVE_LLM=1 once Members 1 & 2 merge their modules and Ollama/Groq is active.",
)
def test_e2e_live_llm_smoke(trapped_consumable_input):
    """Live integration gate once all 6 components are merged."""
    start = time.perf_counter()
    result = run_pricing_pipeline(trapped_consumable_input)
    elapsed = time.perf_counter() - start
    assert elapsed < 15.0
    _assert_clean_deliverable(result, expect_mandatory_bundle=True)
