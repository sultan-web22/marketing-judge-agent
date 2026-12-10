from decimal import Decimal
from unittest.mock import patch

import pytest

from engines.stress_test import run_stress_test

from schemas import (
    Decision1HeroPrice,
    Decision2PrimaryBundle,
    Decision3LaunchRulebook,
    FinalDeliverable,
    JudgeDecision,
    LaunchTactic,
    PriceEndingStyle,
    ScenarioName,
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


def _stress_rows() -> list[StressTestTableRow]:
    return [
        StressTestTableRow(
            scenario_label=scenario.value,
            net_profit_formatted="$8.84",
            net_margin_formatted="20.3%",
            status_badge="PASS",
        )
        for scenario in (
            ScenarioName.BASE_CASE,
            ScenarioName.PROMO_CASE,
            ScenarioName.AD_SPIKE_CASE,
        )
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
        launch_tactic_name=LaunchTactic.WELCOME_CODE_PENETRATION,
        approved_max_discount_ceiling_pct=20.0,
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
        approved_report = next(
            report for report in mixed_stress_test_reports if report.offer_id == verdict.selected_offer_id
        )
        assert verdict.approved_max_discount_ceiling_pct <= approved_report.max_safe_discount_pct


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
        launch_tactic_name=LaunchTactic.FULL_PRICE_SKIMMING,
        approved_max_discount_ceiling_pct=0.0,
        judge_reasoning="All candidate offers turned unprofitable under stress testing.",
    )

    with patch(
        "agents.pricing_judge._invoke_judge_llm", return_value=mock_verdict
    ) as judge_inference:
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
    judge_inference.assert_not_called()


@pytest.mark.parametrize("single_unit_trap", [False, True])
def test_judge_caps_discount_at_the_governing_floor(
    trapped_consumable_input,
    trapped_consumable_unit_econ,
    trapped_consumable_market,
    valid_and_invalid_candidates,
    single_unit_trap,
):
    from agents.pricing_judge import run_pricing_judge

    rejected, chosen = valid_and_invalid_candidates.candidates
    economics = trapped_consumable_unit_econ.model_copy(update={
        "single_unit_trap": single_unit_trap,
        "minimum_viable_cart_aov": 45.0 if single_unit_trap else None,
        "survival_floor_price": 90.0,
    })
    chosen = chosen.model_copy(update={
        "hero_unit_price": 100.0,
        "ending_style": PriceEndingStyle.WHOLE_PRESTIGE,
        "bundle_price": 50.0 if single_unit_trap else 100.0,
    })
    offers = valid_and_invalid_candidates.model_copy(update={"candidates": [rejected, chosen]})
    report = run_stress_test(chosen, trapped_consumable_input, economics)
    assert report.overall_passed
    assert report.max_safe_discount_pct > 10
    draft = JudgeDecision(
        approved=True,
        selected_offer_id=chosen.offer_id,
        launch_tactic_name=LaunchTactic.WELCOME_CODE_PENETRATION,
        approved_max_discount_ceiling_pct=25,
        judge_reasoning="The winning offer passed the scenario checks.",
    )

    with patch("agents.pricing_judge._invoke_judge_llm", return_value=draft):
        verdict = run_pricing_judge(economics, trapped_consumable_market, offers, [report])

    assert verdict.approved
    assert verdict.selected_offer_id == chosen.offer_id
    discount = Decimal(str(verdict.approved_max_discount_ceiling_pct))
    multiplier = Decimal("1") - discount / 100
    if single_unit_trap:
        assert discount == 10
        assert Decimal(str(chosen.bundle_price)) * multiplier >= 45
    else:
        assert 9.9 <= float(discount) < 10
        assert Decimal(str(chosen.hero_unit_price)) * multiplier > 90


# ==============================================================================
# VTR-04: BOUNDED RETRY TERMINATION TEST (orchestrator.py)
# ==============================================================================

@pytest.mark.parametrize("has_economically_eligible_offer", [False, True])
def test_orchestrator_halts_after_max_two_retries(
    trapped_consumable_input,
    trapped_consumable_unit_econ,
    trapped_consumable_market,
    valid_and_invalid_candidates,
    has_economically_eligible_offer,
):
    """Both failed eligibility and failed stress testing reach bounded recovery."""
    from agents.pricing_judge import run_pricing_judge
    from orchestrator import run_pricing_pipeline

    rejected, candidate = valid_and_invalid_candidates.candidates
    cart_price = trapped_consumable_unit_econ.minimum_viable_cart_aov
    if not has_economically_eligible_offer:
        cart_price = round(cart_price - 0.01, 2)
    batch = valid_and_invalid_candidates.model_copy(update={
        "candidates": [
            rejected,
            candidate.model_copy(update={
                "bundle_price": cart_price,
                "free_shipping_threshold": cart_price,
            }),
        ],
    })

    with (
        patch("orchestrator.run_market_analyst", return_value=trapped_consumable_market),
        patch("orchestrator.run_offer_architect", return_value=batch) as architect,
        patch("orchestrator.run_stress_test", wraps=run_stress_test) as stress,
        patch("orchestrator.run_pricing_judge", wraps=run_pricing_judge) as judge,
        patch("agents.pricing_judge._invoke_judge_llm") as judge_inference,
        patch("orchestrator.run_report_writer") as report,
    ):
        result = run_pricing_pipeline(trapped_consumable_input)

    assert architect.call_count == 3
    assert architect.call_args_list[0].kwargs["revision_feedback"] is None
    assert all(attempt.kwargs["revision_feedback"] for attempt in architect.call_args_list[1:])
    expected_evaluations = 3 if has_economically_eligible_offer else 0
    assert stress.call_count == expected_evaluations
    assert judge.call_count == expected_evaluations
    judge_inference.assert_not_called()
    report.assert_not_called()
    assert isinstance(result, FinalDeliverable)
    assert not result.is_viable
    assert result.no_viable_offer is not None
    assert result.no_viable_offer.actionable_next_steps
    assert result.decision_1_hero is None
    assert result.decision_2_bundle is None
    assert result.decision_3_rulebook is None
    assert all(token not in result.model_dump_json() for token in FORBIDDEN_INTERNAL_TOKENS)


def test_orchestrator_recovers_when_current_costs_fail_before_inference(
    trapped_consumable_input,
):
    from orchestrator import run_pricing_pipeline

    costly_input = trapped_consumable_input.model_copy(update={"landed_cogs_per_unit": 20.0})
    with patch("orchestrator.run_market_analyst") as market:
        result = run_pricing_pipeline(costly_input)

    market.assert_not_called()
    assert not result.is_viable
    assert not result.stress_test_matrix
    assert result.no_viable_offer is not None
    assert 0 < result.no_viable_offer.required_cogs_reduction_pct <= 100
    assert result.no_viable_offer.actionable_next_steps


@pytest.mark.parametrize("model_reply", [None, {"candidates": "internal provider diagnostic"}])
def test_orchestrator_bounds_malformed_or_refused_proposals(
    trapped_consumable_input,
    trapped_consumable_market,
    model_reply,
):
    from orchestrator import PricingInferenceError, run_pricing_pipeline

    with (
        patch("orchestrator.run_market_analyst", return_value=trapped_consumable_market),
        patch("agents.offer_architect.call_structured_llm", return_value=model_reply) as propose,
        patch("orchestrator.run_stress_test") as stress,
        patch("orchestrator.run_pricing_judge") as judge,
        patch("orchestrator.run_report_writer") as report,
        pytest.raises(PricingInferenceError, match=r"^Offer proposals could not be completed\.$"),
    ):
        run_pricing_pipeline(trapped_consumable_input)

    assert propose.call_count == 3
    stress.assert_not_called()
    judge.assert_not_called()
    report.assert_not_called()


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
        launch_tactic_name=LaunchTactic.FULL_PRICE_SKIMMING,
        approved_max_discount_ceiling_pct=15.375,
        judge_reasoning="3-pack passes all three stress-test scenarios cleanly.",
    )

    # Simulate an LLM leaking raw variable names into its draft text
    leaky_llm_draft = FinalDeliverable(
        decision_1_hero=Decision1HeroPrice(
            retail_price_formatted="$17.99",
            price_ending_strategy=PriceEndingStyle.CHARM_99,
            per_use_value_framing="$1.12 per serving",
        ),
        decision_2_bundle=Decision2PrimaryBundle(
            is_mandatory_default=True,
            bundle_title="3-Bottle Cold Brew Starter Pack",
            bundle_units=3,
            bundle_price_formatted="$44.99",
            free_shipping_threshold_formatted="$40.00",
            bnpl_recommendation="Disable BNPL for carts under $75.",
        ),
        decision_3_rulebook=Decision3LaunchRulebook(
            launch_pricing_tactic=LaunchTactic.FULL_PRICE_SKIMMING,
            hard_max_discount_ceiling="15%",
            guardrail_warning="Never discount beyond 15% on paid social traffic.",
        ),
        executive_summary="Because single_unit_trap is True and survival_floor_price is $16.50, sell the 3-pack.",
        unit_economics_health_summary=(
            "Cart must clear minimum_viable_cart_aov of $34.00 after 0.029 fees. "
            "The raw gateway fee is 2.90%."
        ),
        single_unit_warning_callout="Warning: single_unit_trap triggered; offer_trap_violator was rejected.",
        competitor_positioning_summary="Priced between vw_too_cheap ($16.51) and vw_too_expensive ($24.00).",
        stress_test_matrix=_stress_rows(),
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
    assert "2.90%" not in final_output.unit_economics_health_summary
    assert final_output.decision_2_bundle.bundle_units == approved_offer.bundle_units
    rendered_ceiling = final_output.decision_3_rulebook.hard_max_discount_ceiling
    assert Decimal(rendered_ceiling.removesuffix("%")) == Decimal("15.375")
    for row, scenario in zip(
        final_output.stress_test_matrix, approved_report.bundle_scenarios, strict=True
    ):
        assert Decimal(row.net_margin_formatted.removesuffix("%")) == Decimal(
            str(scenario.net_margin_pct)
        )


@pytest.mark.parametrize(
    "provider_body",
    [{"choices": [None]}, {"choices": [{"message": None}]}, {"choices": []}, "invalid response"],
    ids=["null-choice", "null-message", "no-choices", "wrong-body-type"],
)
def test_malformed_provider_response_surfaces_as_pricing_inference_error(
    nile_roast_input, monkeypatch, provider_body
):
    from httpx import Client, MockTransport, Response
    from openai import OpenAI

    from orchestrator import PricingInferenceError, run_pricing_pipeline

    transport = MockTransport(lambda request: Response(200, json=provider_body))
    with OpenAI(
        base_url="http://offline.test/v1",
        api_key="offline-test",
        http_client=Client(transport=transport),
    ) as client:
        monkeypatch.setattr("agents.llm_client.get_llm_client", lambda: (client, "offline-test"))
        with pytest.raises(PricingInferenceError, match="Market analysis could not be completed"):
            run_pricing_pipeline(nile_roast_input)
