"""Mocked end-to-end archetype checks using schema-complete synthetic data."""

import os
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest

from engines.stress_test import run_stress_test
from schemas import (
    CandidateOffer,
    Decision1HeroPrice,
    Decision2PrimaryBundle,
    Decision3LaunchRulebook,
    FinalDeliverable,
    JudgeDecision,
    LaunchTactic,
    MarketAnalysisOutput,
    OfferArchitectOutput,
    PriceEndingStyle,
    ScenarioName,
    StressTestTableRow,
)
from tests.confest import _make_market
from tests.test_judge_masking import FORBIDDEN_INTERNAL_TOKENS


def _rows() -> list[StressTestTableRow]:
    return [
        StressTestTableRow(
            scenario_label=scenario.value,
            net_profit_formatted="$1.00",
            net_margin_formatted="10%",
            status_badge="PASS",
        )
        for scenario in (
            ScenarioName.BASE_CASE,
            ScenarioName.PROMO_CASE,
            ScenarioName.AD_SPIKE_CASE,
        )
    ]


def _draft(
    *,
    hero_price: str,
    ending: PriceEndingStyle,
    bundle_title: str,
    bundle_units: int,
    bundle_price: str,
    mandatory: bool,
    tactic: LaunchTactic,
    bnpl_text: str,
    assumed: list[str] | None = None,
) -> FinalDeliverable:
    return FinalDeliverable(
        decision_1_hero=Decision1HeroPrice(
            retail_price_formatted=hero_price,
            price_ending_strategy=ending,
            per_use_value_framing="Show the supplied unit count and price clearly.",
        ),
        decision_2_bundle=Decision2PrimaryBundle(
            is_mandatory_default=mandatory,
            bundle_title=bundle_title,
            bundle_units=bundle_units,
            bundle_price_formatted=bundle_price,
            free_shipping_threshold_formatted=bundle_price,
            bnpl_recommendation=bnpl_text,
        ),
        decision_3_rulebook=Decision3LaunchRulebook(
            launch_pricing_tactic=tactic,
            hard_max_discount_ceiling="10%",
            guardrail_warning="Keep promotional prices inside the tested limit.",
        ),
        executive_summary="Tested synthetic offer for offline pipeline coverage.",
        unit_economics_health_summary="The scenario report contains deterministic order economics.",
        single_unit_warning_callout="Lead with the multi-unit checkout." if mandatory else None,
        competitor_positioning_summary="Position against the supplied direct listing sample.",
        stress_test_matrix=_rows(),
        merchandising_checklist=["Display the price and included unit count."],
        assumed_benchmarks_disclosure=assumed or [],
    )


def _assert_clean_deliverable(deliverable: FinalDeliverable, expect_mandatory_bundle: bool) -> None:
    assert isinstance(deliverable, FinalDeliverable)
    assert deliverable.is_viable
    assert deliverable.decision_1_hero is not None
    assert deliverable.decision_2_bundle is not None
    assert deliverable.decision_3_rulebook is not None
    assert deliverable.decision_1_hero.retail_price_formatted.startswith("$")
    assert deliverable.decision_2_bundle.is_mandatory_default is expect_mandatory_bundle
    assert deliverable.decision_2_bundle.bundle_price_formatted.startswith("$")
    assert deliverable.decision_3_rulebook.hard_max_discount_ceiling.endswith("%")
    assert len(deliverable.stress_test_matrix) == 3
    assert len(deliverable.merchandising_checklist) >= 1

    serialized = deliverable.model_dump_json()
    for token in FORBIDDEN_INTERNAL_TOKENS:
        assert token not in serialized, f"Leaked internal token in E2E output: {token}"


def test_e2e_trapped_consumable_archetype(
    trapped_consumable_input,
    trapped_consumable_unit_econ,
    valid_and_invalid_candidates,
):
    """VTR-06 (Archetype 1): Trapped Consumable enforces mandatory bundle default."""
    mock_judge_llm = JudgeDecision(
        approved=True,
        selected_offer_id="offer_approved_3pack",
        revision_feedback_for_architect=None,
        launch_tactic_name=LaunchTactic.WELCOME_CODE_PENETRATION,
        approved_max_discount_ceiling_pct=15.0,
        judge_reasoning="The three-unit offer clears all three deterministic scenarios.",
    )
    draft = _draft(
        hero_price="$17.99",
        ending=PriceEndingStyle.CHARM_99,
        bundle_title="3-Bottle Cold Brew Starter Pack",
        bundle_units=3,
        bundle_price="$44.99",
        mandatory=True,
        tactic=LaunchTactic.WELCOME_CODE_PENETRATION,
        bnpl_text="Not needed for this cart value.",
    )

    from orchestrator import run_pricing_pipeline

    # Preserve the economics violation while making the mocked model response
    # pass the architect's cent precision and price-ending checks.
    rejected, approved = valid_and_invalid_candidates.candidates
    rejected = rejected.model_copy(
        update={"hero_unit_price": 10.99, "ending_style": PriceEndingStyle.CHARM_99},
    )
    offer_batch = OfferArchitectOutput(candidates=[rejected, approved])
    assert rejected.check_economics(trapped_consumable_unit_econ)
    market = _make_market(trapped_consumable_input, trapped_consumable_unit_econ)

    start = time.perf_counter()
    with (
        patch("agents.market_analyst.call_structured_llm", return_value=market),
        patch("agents.offer_architect.call_structured_llm", return_value=offer_batch),
        patch("orchestrator.run_stress_test", wraps=run_stress_test) as stress,
        patch("agents.pricing_judge._invoke_judge_llm", return_value=mock_judge_llm),
        patch("agents.report_writer._invoke_report_llm", return_value=draft),
    ):
        result = run_pricing_pipeline(trapped_consumable_input)
    assert time.perf_counter() - start < 15.0
    stress.assert_called_once()
    stressed_offer, stressed_input, stressed_economics = stress.call_args.args
    assert stressed_offer.offer_id == approved.offer_id
    assert stressed_input == trapped_consumable_input
    assert stressed_economics == trapped_consumable_unit_econ
    _assert_clean_deliverable(result, expect_mandatory_bundle=True)
    assert result.single_unit_warning_callout is not None
    assert result.decision_2_bundle.bundle_units == approved.bundle_units


def test_e2e_mid_tier_skincare_zero_telemetry_archetype(
    mid_tier_skincare_input,
    mid_tier_skincare_unit_econ,
):
    """VTR-06 (Archetype 2): Zero-telemetry skincare retains fallback disclosure."""
    from orchestrator import run_pricing_pipeline

    econ = mid_tier_skincare_unit_econ
    assert not econ.single_unit_trap
    market: MarketAnalysisOutput = _make_market(mid_tier_skincare_input, econ)
    offers = OfferArchitectOutput(
        candidates=[
            CandidateOffer(
                offer_id="offer_serum_hero",
                hero_unit_price=55.00,
                ending_style=PriceEndingStyle.WHOLE_PRESTIGE,
                per_use_framing="Compare the single-serum price with the two-bottle routine.",
                bundle_name="Two-Bottle AM/PM Routine Duo",
                bundle_units=2,
                bundle_price=98.00,
                free_shipping_threshold=98.00,
                enable_bnpl=False,
                merchandising_rationale="Offer the duo as an optional routine upsell.",
            ),
            CandidateOffer(
                offer_id="offer_serum_alt",
                hero_unit_price=58.00,
                ending_style=PriceEndingStyle.WHOLE_PRESTIGE,
                per_use_framing="Compare the single-serum price with the two-bottle routine.",
                bundle_name="Two-Bottle Routine Duo",
                bundle_units=2,
                bundle_price=105.00,
                free_shipping_threshold=105.00,
                enable_bnpl=False,
                merchandising_rationale="Test a higher reference price with the same optional routine.",
            ),
        ]
    )
    verdict = JudgeDecision(
        approved=True,
        selected_offer_id="offer_serum_hero",
        revision_feedback_for_architect=None,
        launch_tactic_name=LaunchTactic.FULL_PRICE_SKIMMING,
        approved_max_discount_ceiling_pct=10.0,
        judge_reasoning="The chosen offer passes the modeled scenarios.",
    )
    draft = _draft(
        hero_price="$55.00",
        ending=PriceEndingStyle.WHOLE_PRESTIGE,
        bundle_title="Two-Bottle AM/PM Routine Duo",
        bundle_units=2,
        bundle_price="$98.00",
        mandatory=False,
        tactic=LaunchTactic.FULL_PRICE_SKIMMING,
        bnpl_text="No installment prompt for this cart.",
        assumed=econ.assumed_defaults_notes,
    )
    with (
        patch("agents.market_analyst.call_structured_llm", return_value=market),
        patch("agents.offer_architect.call_structured_llm", return_value=offers),
        patch("agents.pricing_judge._invoke_judge_llm", return_value=verdict),
        patch("agents.report_writer._invoke_report_llm", return_value=draft),
    ):
        result = run_pricing_pipeline(mid_tier_skincare_input)

    _assert_clean_deliverable(result, expect_mandatory_bundle=False)
    assert result.single_unit_warning_callout is None
    assert len(result.assumed_benchmarks_disclosure) == 2


def test_e2e_high_ticket_durable_bnpl_archetype(high_ticket_durable_input):
    """VTR-06 (Archetype 3): High-ticket durable retains BNPL recommendation."""
    from engines.unit_economics import compute_unit_economics
    from orchestrator import run_pricing_pipeline

    econ = compute_unit_economics(high_ticket_durable_input)
    assert not econ.single_unit_trap
    market = _make_market(high_ticket_durable_input, econ)
    offers = OfferArchitectOutput(
        candidates=[
            CandidateOffer(
                offer_id="offer_dutch_oven_145",
                hero_unit_price=145.00,
                ending_style=PriceEndingStyle.WHOLE_PRESTIGE,
                per_use_framing="Use the listed 5.5 Qt capacity as the product reference.",
                bundle_name="Single 5.5 Qt Dutch Oven",
                bundle_units=1,
                bundle_price=145.00,
                free_shipping_threshold=125.00,
                enable_bnpl=True,
                merchandising_rationale="Present installments on this high-ticket durable purchase.",
            ),
            CandidateOffer(
                offer_id="offer_dutch_oven_129",
                hero_unit_price=129.00,
                ending_style=PriceEndingStyle.WHOLE_PRESTIGE,
                per_use_framing="Use the listed 5.5 Qt capacity as the product reference.",
                bundle_name="Single 5.5 Qt Dutch Oven",
                bundle_units=1,
                bundle_price=129.00,
                free_shipping_threshold=125.00,
                enable_bnpl=True,
                merchandising_rationale="Test a lower whole-number price with installment display.",
            ),
        ]
    )
    verdict = JudgeDecision(
        approved=True,
        selected_offer_id="offer_dutch_oven_145",
        revision_feedback_for_architect=None,
        launch_tactic_name=LaunchTactic.FULL_PRICE_SKIMMING,
        approved_max_discount_ceiling_pct=20.0,
        judge_reasoning="The selected durable offer passes each modeled scenario.",
    )
    draft = _draft(
        hero_price="$145.00",
        ending=PriceEndingStyle.WHOLE_PRESTIGE,
        bundle_title="Single 5.5 Qt Dutch Oven",
        bundle_units=1,
        bundle_price="$145.00",
        mandatory=False,
        tactic=LaunchTactic.FULL_PRICE_SKIMMING,
        bnpl_text="Offer installment display on this high-ticket cart.",
    )
    with (
        patch("agents.market_analyst.call_structured_llm", return_value=market),
        patch("agents.offer_architect.call_structured_llm", return_value=offers),
        patch("agents.pricing_judge._invoke_judge_llm", return_value=verdict),
        patch("agents.report_writer._invoke_report_llm", return_value=draft),
    ):
        result = run_pricing_pipeline(high_ticket_durable_input)

    _assert_clean_deliverable(result, expect_mandatory_bundle=False)
    assert "installment" in result.decision_2_bundle.bnpl_recommendation.lower()


def test_streamlit_preset_submits_and_renders_real_economics_recovery():
    app_path = Path(__file__).resolve().parents[1] / "ui" / "app.py"
    app = AppTest.from_file(str(app_path)).run()
    assert not app.exception

    preset = app.button(key="pricing_form_preset_btn_Specialty Coffee (Nile Roast Cold Brew)")
    preset.click().run()
    assert app.text_input(key="pricing_form_product_name").value == "Nile Roast Cold Brew"

    app.number_input(key="pricing_form_landed_cogs_per_unit").set_value(50.0)
    app.button(key="pricing_form_submit_btn").click().run()

    assert not app.exception
    assert not app.error
    assert "OFFER RECOVERY" in [caption.value for caption in app.caption]
    assert any("COGS reduction" in text.value for text in app.text)
    assert not app.table


@pytest.mark.live_llm
@pytest.mark.skipif(
    os.getenv("RUN_LIVE_LLM") != "1",
    reason="Set RUN_LIVE_LLM=1 when the configured provider is ready.",
)
def test_e2e_live_llm_smoke(trapped_consumable_input):
    """Live integration gate, excluded from the ordinary offline suite."""
    from orchestrator import run_pricing_pipeline

    start = time.perf_counter()
    result = run_pricing_pipeline(trapped_consumable_input)
    assert time.perf_counter() - start < 15.0
    _assert_clean_deliverable(result, expect_mandatory_bundle=True)
