"""Offline contract tests for the market and offer models.

These tests check the current Pydantic boundary and reconcile the viable
deliverable example with the deterministic stress engine.
"""

import json
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from engines.stress_test import run_stress_test
from schemas import (
    CandidateOffer,
    DeterministicCompetitorStats,
    FinalDeliverable,
    JudgeDecision,
    LaunchTactic,
    MarketAnalysisOutput,
    OfferArchitectOutput,
    PricingInput,
    UnitEconomicsResult,
)


FIXTURES = Path(__file__).parent / "fixtures" / "market_offer"
PROMPTS = Path(__file__).parents[1] / "prompts"
MARKET_FIELDS = {
    "recommended_tier",
    "competitor_stats",
    "in_middle_dead_zone",
    "dead_zone_reasoning",
    "strategic_positioning_notes",
}


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def load_first_fenced_json(prompt_name: str) -> dict:
    """Load a prompt's example as JSON so it cannot silently drift from the contract."""
    prompt = (PROMPTS / prompt_name).read_text(encoding="utf-8")
    match = re.search(r"```json\s*(.*?)\s*```", prompt, flags=re.DOTALL)
    assert match is not None, f"{prompt_name} must contain a fenced JSON example"
    return json.loads(match.group(1))


@pytest.fixture
def nontrapped_economics() -> UnitEconomicsResult:
    return UnitEconomicsResult(
        applied_return_rate_pct=4.0,
        applied_cac=25.0,
        payment_gateway_fee_pct=2.9,
        survival_floor_price=15.58,
        target_retail_price_with_wholesale=28.33,
        single_unit_contribution_at_floor=-11.50,
        order_margin_at_bundle=16.36,
        single_unit_trap=False,
        minimum_viable_cart_aov=None,
    )


def test_market_and_offer_fixtures_validate() -> None:
    market = MarketAnalysisOutput.model_validate(load_fixture("market_analysis.json"))
    offers = OfferArchitectOutput.model_validate(load_fixture("offer_candidates.json"))

    assert market.competitor_stats == DeterministicCompetitorStats(
        direct_competitor_price_min=4.5,
        direct_competitor_price_median=5.0,
        direct_competitor_price_max=5.75,
    )
    assert len(offers.candidates) == 2
    assert "no observed standalone price headroom" in market.dead_zone_reasoning


def test_market_prompt_example_matches_root_schema_and_stated_economics() -> None:
    response = load_first_fenced_json("market_analyst.md")
    assert set(response) == MARKET_FIELDS
    example = MarketAnalysisOutput.model_validate(response)
    assert example.competitor_stats.direct_competitor_price_min == 19.0
    assert example.competitor_stats.direct_competitor_price_median == 24.0
    assert example.competitor_stats.direct_competitor_price_max == 32.0


def test_offer_runtime_prompt_uses_current_inputs_without_fixed_example_prices() -> None:
    prompt = (PROMPTS / "offer_architect.md").read_text()
    assert "revision_feedback" in prompt
    assert "recommended_min_bundle_units" in prompt
    assert "14.99" not in prompt
    assert "```json" not in prompt


def test_both_saved_offer_candidates_clear_floor_and_aov_including_equality(
    unit_econ_nile: UnitEconomicsResult,
) -> None:
    offers = OfferArchitectOutput.model_validate(load_fixture("offer_candidates.json"))
    assert len(offers.candidates) == 2
    for candidate in offers.candidates:
        assert candidate.check_economics(unit_econ_nile) == []
    assert offers.candidates[0].ending_style.value == ".99 Charm"
    assert offers.candidates[0].hero_unit_price == 10.99
    assert offers.candidates[1].ending_style.value == ".95 Charm"
    assert offers.candidates[1].hero_unit_price == 10.95

    at_minimum = offers.candidates[0].model_copy(
        update={
            "offer_id": "exact-aov-boundary",
            "bundle_price": unit_econ_nile.minimum_viable_cart_aov,
        }
    )
    assert at_minimum.bundle_price == 42.13
    assert at_minimum.check_economics(unit_econ_nile) == []


def test_market_provider_schema_exposes_only_supported_market_fields() -> None:
    schema = MarketAnalysisOutput.model_json_schema()
    assert set(schema["properties"]) == set(schema["required"]) == MARKET_FIELDS
    market = MarketAnalysisOutput.model_validate(load_fixture("market_analysis.json"))
    assert set(market.model_dump(mode="json")) == MARKET_FIELDS


def test_trap_partition_keeps_eligible_bundle_and_rejects_insufficient_order(
    unit_econ_nile: UnitEconomicsResult,
) -> None:
    good = CandidateOffer.model_validate(load_fixture("offer_candidates.json")["candidates"][0])
    below_aov = good.model_copy(update={"offer_id": "under-aov", "bundle_price": 42.12})
    one_unit = good.model_copy(update={"offer_id": "one-unit", "bundle_units": 1})
    below_floor = good.model_copy(update={"offer_id": "at-floor", "hero_unit_price": 9.99})

    output = OfferArchitectOutput(candidates=[good, below_aov, one_unit])
    valid, rejected = output.partition_candidates(unit_econ_nile)
    assert [offer.offer_id for offer in valid] == [good.offer_id]
    assert {offer.offer_id for offer, _ in rejected} == {"under-aov", "one-unit"}
    assert any("minimum_viable_cart_aov" in reason for _, reasons in rejected for reason in reasons)
    assert any("bundle_units" in reason for _, reasons in rejected for reason in reasons)
    assert below_floor.check_economics(unit_econ_nile)[0].startswith("hero_unit_price")


def test_nontrap_allows_one_unit_bundle_but_still_requires_hero_above_floor(
    nontrapped_economics: UnitEconomicsResult,
) -> None:
    candidate = CandidateOffer(
        offer_id="single-serum",
        hero_unit_price=29.99,
        ending_style=".99 Charm",
        per_use_framing="$29.99 per bottle",
        bundle_name="Single serum",
        bundle_units=1,
        bundle_price=30.0,
        free_shipping_threshold=40.0,
        enable_bnpl=False,
        merchandising_rationale="Single-unit purchase is viable for this reference case.",
    )
    assert candidate.hero_unit_price == 29.99
    assert candidate.check_economics(nontrapped_economics) == []
    assert candidate.model_copy(update={"hero_unit_price": 15.58}).check_economics(
        nontrapped_economics
    )


@pytest.mark.parametrize(
    "fixture_name",
    ["viable_final_deliverable.json", "nonviable_final_deliverable.json"],
)
def test_final_deliverable_examples_validate_both_viability_states(fixture_name: str) -> None:
    deliverable = FinalDeliverable.model_validate(load_fixture(fixture_name))
    assert deliverable.is_viable is fixture_name.startswith("viable_")
    assert (deliverable.no_viable_offer is None) is deliverable.is_viable


def test_viable_deliverable_matches_passing_nile_roast_offer(
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
) -> None:
    offers = OfferArchitectOutput.model_validate(load_fixture("offer_candidates.json"))
    starter_case, value_case = offers.candidates
    assert not run_stress_test(starter_case, nile_roast_input, unit_econ_nile).overall_passed
    report = run_stress_test(value_case, nile_roast_input, unit_econ_nile)
    assert report.overall_passed

    deliverable = FinalDeliverable.model_validate(load_fixture("viable_final_deliverable.json"))
    assert deliverable.is_viable
    assert deliverable.decision_1_hero is not None
    assert deliverable.decision_2_bundle is not None
    assert deliverable.decision_3_rulebook is not None
    assert deliverable.decision_1_hero.retail_price_formatted == f"${value_case.hero_unit_price:.2f}"
    assert deliverable.decision_1_hero.price_ending_strategy == value_case.ending_style
    assert deliverable.decision_1_hero.per_use_value_framing == value_case.per_use_framing
    assert deliverable.decision_2_bundle.is_mandatory_default is unit_econ_nile.single_unit_trap
    assert deliverable.decision_2_bundle.bundle_title == value_case.bundle_name
    assert deliverable.decision_2_bundle.bundle_units == value_case.bundle_units
    assert deliverable.decision_2_bundle.bundle_price_formatted == f"${value_case.bundle_price:.2f}"
    assert deliverable.decision_2_bundle.free_shipping_threshold_formatted == (
        f"${value_case.free_shipping_threshold:.2f}"
    )
    assert deliverable.decision_3_rulebook.hard_max_discount_ceiling == (
        f"{report.max_safe_discount_pct:.1f}%"
    )
    for row, scenario in zip(deliverable.stress_test_matrix, report.bundle_scenarios, strict=True):
        assert row.scenario_label == scenario.scenario.value
        assert row.net_profit_formatted == f"${scenario.net_profit_per_order:.2f}"
        assert row.net_margin_formatted == f"{scenario.net_margin_pct:.2f}%"
        assert row.status_badge == ("PASS" if scenario.passed else "FAIL")


def test_final_deliverable_rejects_missing_decisions_and_recovery() -> None:
    viable = load_fixture("viable_final_deliverable.json")
    viable["decision_3_rulebook"] = None
    with pytest.raises(ValidationError, match="All 3 decisions"):
        FinalDeliverable.model_validate(viable)

    nonviable = load_fixture("nonviable_final_deliverable.json")
    nonviable["no_viable_offer"] = None
    with pytest.raises(ValidationError, match="no_viable_offer is required"):
        FinalDeliverable.model_validate(nonviable)


def test_agent_output_cardinality_and_extra_keys_are_rejected() -> None:
    candidates = load_fixture("offer_candidates.json")
    with pytest.raises(ValidationError):
        OfferArchitectOutput(candidates=candidates["candidates"][:1])

    viable = load_fixture("viable_final_deliverable.json")
    viable["uncontracted_internal_flag"] = True
    with pytest.raises(ValidationError):
        FinalDeliverable.model_validate(viable)


def _market_response(**overrides: object) -> dict:
    response = load_fixture("market_analysis.json")
    response.update(overrides)
    return response


@pytest.mark.parametrize(
    ("prices", "expected"),
    [
        ([19.0, 28.0, 24.0, 32.0], (19.0, 26.0, 32.0)),
        ([19.0, 24.0, 28.0, 32.0, 36.0], (19.0, 28.0, 36.0)),
        ([19.0, 24.0, 24.0, 32.0], (19.0, 24.0, 32.0)),
    ],
)
def test_market_entrypoint_supplies_only_direct_competitor_statistics(
    monkeypatch: pytest.MonkeyPatch,
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
    prices: list[float],
    expected: tuple[float, float, float],
) -> None:
    import agents.market_analyst as market_agent

    direct = [
        nile_roast_input.direct_competitors[index % 3].model_copy(update={"price": price})
        for index, price in enumerate(prices)
    ]
    raw_input = nile_roast_input.model_copy(
        update={"direct_competitors": direct, "substitute_alternatives": [
            nile_roast_input.substitute_alternatives[0].model_copy(update={"price": 100.0})
        ]}
    )
    captured: dict[str, object] = {}

    def fake_call(system_prompt: str, user_payload: str, schema: type) -> dict:
        captured["prompt"] = system_prompt
        captured["payload"] = json.loads(user_payload)
        captured["schema"] = schema
        return _market_response()

    monkeypatch.setattr(market_agent, "call_structured_llm", fake_call)
    output = market_agent.run_market_analyst(raw_input, unit_econ_nile)

    payload = captured["payload"]
    assert captured["schema"] is MarketAnalysisOutput
    assert "raw_input" in payload and "unit_economics" in payload
    assert payload["raw_input"]["substitute_alternatives"][0]["price"] == 100.0
    assert payload["competitor_stats"] == {
        "direct_competitor_price_min": expected[0],
        "direct_competitor_price_median": expected[1],
        "direct_competitor_price_max": expected[2],
    }
    assert output.competitor_stats.direct_competitor_price_min == expected[0]
    assert output.competitor_stats.direct_competitor_price_median == expected[1]
    assert output.competitor_stats.direct_competitor_price_max == expected[2]


def test_market_entrypoint_overwrites_forged_stats_and_keeps_prompt_separate(
    monkeypatch: pytest.MonkeyPatch,
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
) -> None:
    import agents.market_analyst as market_agent

    forged = _market_response(
        competitor_stats={
            "direct_competitor_price_min": 1.0,
            "direct_competitor_price_median": 2.0,
            "direct_competitor_price_max": 1000.0,
        }
    )
    calls: list[tuple[str, str, type]] = []

    def fake_call(system_prompt: str, user_payload: str, schema: type) -> dict:
        calls.append((system_prompt, user_payload, schema))
        return forged

    monkeypatch.setattr(market_agent, "call_structured_llm", fake_call)
    output = market_agent.run_market_analyst(nile_roast_input, unit_econ_nile)
    prompt, payload_json, schema = calls[0]
    assert prompt != payload_json
    assert "raw_input" in json.loads(payload_json)
    assert schema is MarketAnalysisOutput
    assert output.competitor_stats == DeterministicCompetitorStats(
        direct_competitor_price_min=4.5,
        direct_competitor_price_median=5.0,
        direct_competitor_price_max=5.75,
    )


@pytest.mark.parametrize("price", [float("inf"), float("nan")])
def test_market_entrypoint_rejects_nonfinite_competitor_prices_before_inference(
    monkeypatch: pytest.MonkeyPatch,
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
    price: float,
) -> None:
    import agents.market_analyst as market_agent

    competing_offers = [
        nile_roast_input.direct_competitors[0].model_copy(update={"price": price}),
        *nile_roast_input.direct_competitors[1:],
    ]
    invalid_input = nile_roast_input.model_copy(update={"direct_competitors": competing_offers})

    def unexpected_call(*_args):
        pytest.fail("Invalid input must be rejected before inference")

    monkeypatch.setattr(market_agent, "call_structured_llm", unexpected_call)
    with pytest.raises(ValueError, match="finite"):
        market_agent.run_market_analyst(invalid_input, unit_econ_nile)


@pytest.mark.parametrize("floor", [5.75, 6.25])
def test_market_floor_at_or_above_market_max_uses_observed_headroom(
    monkeypatch: pytest.MonkeyPatch,
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
    floor: float,
) -> None:
    import agents.market_analyst as market_agent

    high_floor_econ = unit_econ_nile.model_copy(update={"survival_floor_price": floor})
    response = _market_response(
        in_middle_dead_zone=True,
        dead_zone_reasoning="The standalone market comfortably clears the floor.",
        strategic_positioning_notes="Price the carton on its supplied product facts.",
    )
    monkeypatch.setattr(market_agent, "call_structured_llm", lambda *_: response)
    result = market_agent.run_market_analyst(nile_roast_input, high_floor_econ)
    assert not result.in_middle_dead_zone
    assert "no observed standalone price headroom" in result.dead_zone_reasoning
    assert f"${floor:.2f}" in result.dead_zone_reasoning
    assert "$5.75" in result.dead_zone_reasoning


@pytest.mark.parametrize("response", [None, {"recommended_tier": "not-a-tier"}, {"candidates": []}])
def test_market_entrypoint_fails_closed_on_refusal_or_malformed_response(
    monkeypatch: pytest.MonkeyPatch,
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
    response: object,
) -> None:
    import agents.market_analyst as market_agent

    monkeypatch.setattr(market_agent, "call_structured_llm", lambda *_: response)
    with pytest.raises((ValidationError, ValueError)):
        market_agent.run_market_analyst(nile_roast_input, unit_econ_nile)


def _offer_candidate(
    offer_id: str,
    *,
    hero: float = 10.99,
    ending: str = ".99 Charm",
    units: int = 9,
    bundle: float = 49.99,
    threshold: float = 49.99,
    bnpl: bool = False,
) -> dict:
    return {
        "offer_id": offer_id,
        "hero_unit_price": hero,
        "ending_style": ending,
        "per_use_framing": f"Compare the {units}-unit case with the single-unit price.",
        "bundle_name": f"{units}-Unit Starter Case",
        "bundle_units": units,
        "bundle_price": bundle,
        "free_shipping_threshold": threshold,
        "enable_bnpl": bnpl,
        "merchandising_rationale": "Use a distinct cart size to test the intended checkout.",
    }


def _offer_response(*candidates: dict) -> dict:
    return {"candidates": list(candidates)}


def test_offer_entrypoint_payload_and_inclusive_bnpl_threshold(
    monkeypatch: pytest.MonkeyPatch,
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
) -> None:
    import agents.offer_architect as offer_agent

    market = MarketAnalysisOutput.model_validate(load_fixture("market_analysis.json"))
    response = _offer_response(
        _offer_candidate("below-cutoff", bundle=74.99, threshold=74.99, bnpl=True),
        _offer_candidate(
            "at-cutoff", hero=11.95, ending=".95 Charm", units=12, bundle=75.0,
            threshold=75.0, bnpl=False,
        ),
    )
    response["candidates"][0]["per_use_framing"] = "$1.12 per serving"
    captured: dict[str, object] = {}

    def fake_call(system_prompt: str, user_payload: str, schema: type) -> dict:
        captured["prompt"] = system_prompt
        captured["payload"] = json.loads(user_payload)
        captured["schema"] = schema
        return response

    monkeypatch.setattr(offer_agent, "call_structured_llm", fake_call)
    output = offer_agent.run_offer_architect(
        nile_roast_input, unit_econ_nile, market, revision_feedback=None
    )
    payload = captured["payload"]
    assert captured["schema"] is OfferArchitectOutput
    assert set(payload) >= {
        "raw_input", "unit_economics", "market_analysis", "revision_feedback", "bnpl_policy"
    }
    assert payload["raw_input"] == nile_roast_input.model_dump(mode="json")
    assert payload["unit_economics"] == unit_econ_nile.model_dump(mode="json")
    assert payload["market_analysis"] == market.model_dump(mode="json")
    assert set(payload["market_analysis"]) == MARKET_FIELDS
    assert payload["revision_feedback"] is None
    assert "$75.00" in payload["bnpl_policy"]
    assert captured["prompt"] != json.dumps(payload, indent=2)
    assert [offer.enable_bnpl for offer in output.candidates] == [False, True]
    assert "per serving" not in output.candidates[0].per_use_framing
    assert "9-unit bundle" in output.candidates[0].per_use_framing
    assert "12-unit bundle" in output.candidates[1].per_use_framing


@pytest.mark.parametrize(
    ("style", "bundle_price", "expected_copy", "reports_savings"),
    [
        ("bundle_unit_price", 49.99, "$5.55 per unit", False),
        ("bundle_savings", 49.99, "$48.92", True),
        ("bundle_savings", 110.00, "$12.22 per unit", False),
    ],
)
def test_offer_entrypoint_renders_model_selected_framing_from_validated_prices(
    monkeypatch: pytest.MonkeyPatch,
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
    style: str,
    bundle_price: float,
    expected_copy: str,
    reports_savings: bool,
) -> None:
    import agents.offer_architect as offer_agent

    market = MarketAnalysisOutput.model_validate(load_fixture("market_analysis.json"))
    candidate = _offer_candidate("styled", bundle=bundle_price, threshold=bundle_price)
    candidate["per_use_framing"] = style
    response = _offer_response(candidate, _offer_candidate("comparison", units=12, bundle=54.99))
    monkeypatch.setattr(offer_agent, "call_structured_llm", lambda *_: response)

    output = offer_agent.run_offer_architect(nile_roast_input, unit_econ_nile, market)
    copy = output.candidates[0].per_use_framing

    assert expected_copy in copy
    assert ("below the total" in copy.lower()) is reports_savings


def test_recommended_quantity_adds_guidance_without_overriding_offer_economics(
    monkeypatch: pytest.MonkeyPatch,
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
) -> None:
    import agents.offer_architect as offer_agent

    market = MarketAnalysisOutput.model_validate(load_fixture("market_analysis.json"))
    econ = unit_econ_nile.model_copy(update={"recommended_min_bundle_units": 3})
    response = _offer_response(*[
        _offer_candidate(f"case-{units}", units=units)
        for units in [2, 3, 4]
    ])
    monkeypatch.setattr(offer_agent, "call_structured_llm", lambda *_: response)

    output = offer_agent.run_offer_architect(nile_roast_input, econ, market)
    eligible, rejected = output.partition_candidates(econ)

    assert not rejected
    assert [candidate.bundle_units for candidate in eligible] == [2, 3, 4]
    original = response["candidates"][0]["merchandising_rationale"]
    assert eligible[1].merchandising_rationale == original
    for candidate in [eligible[0], eligible[2]]:
        assert candidate.merchandising_rationale.startswith(original)
        guidance = candidate.merchandising_rationale.removeprefix(original)
        assert "3" in guidance and str(candidate.bundle_units) in guidance


@pytest.mark.parametrize(
    "mutate",
    [
        lambda candidates: candidates[1].update(offer_id=candidates[0]["offer_id"]),
        lambda candidates: candidates[0].update(ending_style=".95 Charm"),
        lambda candidates: candidates[0].update(hero_unit_price=10.991),
        lambda candidates: candidates[0].update(bundle_price=float("nan")),
        lambda candidates: candidates[0].update(ending_style="free shipping"),
    ],
    ids=["duplicate-id", "ending-mismatch", "sub-cent", "nonfinite", "invalid-ending-enum"],
)
def test_offer_entrypoint_rejects_malformed_money_ending_and_ids(
    monkeypatch: pytest.MonkeyPatch,
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
    mutate,
) -> None:
    import agents.offer_architect as offer_agent

    market = MarketAnalysisOutput.model_validate(load_fixture("market_analysis.json"))
    candidates = [_offer_candidate("offer-a"), _offer_candidate(
        "offer-b", hero=11.95, ending=".95 Charm", bundle=54.99, threshold=54.99
    )]
    mutate(candidates)
    monkeypatch.setattr(
        offer_agent, "call_structured_llm", lambda *_: _offer_response(*candidates)
    )
    with pytest.raises((ValidationError, ValueError)):
        offer_agent.run_offer_architect(nile_roast_input, unit_econ_nile, market)


@pytest.mark.parametrize("response", [None, {"candidates": []}, {"candidates": [{"offer_id": "x"}]}])
def test_offer_entrypoint_fails_closed_on_refusal_or_malformed_batch(
    monkeypatch: pytest.MonkeyPatch,
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
    response: object,
) -> None:
    import agents.offer_architect as offer_agent

    market = MarketAnalysisOutput.model_validate(load_fixture("market_analysis.json"))
    monkeypatch.setattr(offer_agent, "call_structured_llm", lambda *_: response)
    with pytest.raises((ValidationError, ValueError)):
        offer_agent.run_offer_architect(nile_roast_input, unit_econ_nile, market)


def test_offer_entrypoint_transmits_revision_feedback_verbatim_and_changes_proposal(
    monkeypatch: pytest.MonkeyPatch,
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
) -> None:
    import agents.offer_architect as offer_agent

    market = MarketAnalysisOutput.model_validate(load_fixture("market_analysis.json"))
    feedback = "offer-a failed Promo Case by $3.20; raise the 9-pack cart to $53.19."
    outputs = [
        _offer_response(
            _offer_candidate("offer-a", bundle=49.99, threshold=49.99),
            _offer_candidate("offer-b", hero=11.95, ending=".95 Charm", units=12, bundle=64.99, threshold=64.99),
        ),
        _offer_response(
            _offer_candidate("offer-a-revised", bundle=53.19, threshold=53.19),
            _offer_candidate("offer-b-revised", hero=11.95, ending=".95 Charm", units=12, bundle=64.99, threshold=64.99),
        ),
    ]
    payloads: list[dict] = []

    def fake_call(_prompt: str, user_payload: str, _schema: type) -> dict:
        payloads.append(json.loads(user_payload))
        return outputs.pop(0)

    monkeypatch.setattr(offer_agent, "call_structured_llm", fake_call)
    initial = offer_agent.run_offer_architect(nile_roast_input, unit_econ_nile, market)
    initial_report = run_stress_test(initial.candidates[0], nile_roast_input, unit_econ_nile)
    revised = offer_agent.run_offer_architect(
        nile_roast_input, unit_econ_nile, market, revision_feedback=feedback
    )
    revised_report = run_stress_test(revised.candidates[0], nile_roast_input, unit_econ_nile)
    assert payloads[0]["revision_feedback"] is None
    assert payloads[1]["revision_feedback"] == feedback
    assert initial.candidates[0].bundle_price == 49.99
    assert revised.candidates[0].bundle_price == 53.19
    assert initial_report.offer_id == "offer-a"
    assert revised_report.offer_id == "offer-a-revised"
    assert not initial_report.overall_passed
    assert revised_report.overall_passed


def test_offer_clone_detection_does_not_treat_economically_rejected_boundary_as_duplicate(
    monkeypatch: pytest.MonkeyPatch,
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
) -> None:
    import agents.offer_architect as offer_agent

    market = MarketAnalysisOutput.model_validate(load_fixture("market_analysis.json"))
    clone_a = _offer_candidate("clone-a")
    clone_b = _offer_candidate("clone-b")
    monkeypatch.setattr(
        offer_agent, "call_structured_llm", lambda *_: _offer_response(clone_a, clone_b)
    )
    with pytest.raises(ValueError, match="clone|duplicate|distinct"):
        offer_agent.run_offer_architect(nile_roast_input, unit_econ_nile, market)

    below_aov = _offer_candidate("below-aov", bundle=42.12, threshold=42.12)
    distinct_eligible = _offer_candidate(
        "eligible", hero=11.95, ending=".95 Charm", bundle=54.95, threshold=54.95
    )
    monkeypatch.setattr(
        offer_agent, "call_structured_llm", lambda *_: _offer_response(below_aov, distinct_eligible)
    )
    output = offer_agent.run_offer_architect(nile_roast_input, unit_econ_nile, market)
    valid, rejected = output.partition_candidates(unit_econ_nile)
    assert [item.offer_id for item in valid] == ["eligible"]
    assert [item.offer_id for item, _ in rejected] == ["below-aov"]


def test_actual_architect_partition_covers_aov_equality_and_zero_survivors(
    monkeypatch: pytest.MonkeyPatch,
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
) -> None:
    import agents.offer_architect as offer_agent

    market = MarketAnalysisOutput.model_validate(load_fixture("market_analysis.json"))
    at_minimum = _offer_candidate(
        "at-minimum", bundle=unit_econ_nile.minimum_viable_cart_aov,
        threshold=unit_econ_nile.minimum_viable_cart_aov,
    )
    below_minimum = _offer_candidate("below-minimum", bundle=42.12, threshold=42.12)
    monkeypatch.setattr(
        offer_agent, "call_structured_llm", lambda *_: _offer_response(at_minimum, below_minimum)
    )
    batch = offer_agent.run_offer_architect(nile_roast_input, unit_econ_nile, market)
    valid, rejected = batch.partition_candidates(unit_econ_nile)
    assert [item.offer_id for item in valid] == ["at-minimum"]
    assert [item.offer_id for item, _ in rejected] == ["below-minimum"]
    assert valid[0].free_shipping_threshold == valid[0].bundle_price

    no_viable = _offer_response(
        _offer_candidate("one-unit", units=1, bundle=42.12, threshold=42.12),
        _offer_candidate("short-cart", hero=11.95, ending=".95 Charm", units=2, bundle=42.12, threshold=42.12),
    )
    monkeypatch.setattr(offer_agent, "call_structured_llm", lambda *_: no_viable)
    rejected_batch = offer_agent.run_offer_architect(nile_roast_input, unit_econ_nile, market)
    valid, rejected = rejected_batch.partition_candidates(unit_econ_nile)
    assert valid == []
    assert {offer.offer_id for offer, _ in rejected} == {"one-unit", "short-cart"}


@pytest.mark.parametrize(
    ("input_fixture", "candidates", "expected_bnpl"),
    [
        (
            "skincare_input", [
                _offer_candidate("serum-under", hero=44.99, units=2, bundle=74.99, threshold=60.0),
                _offer_candidate("serum-over", hero=45.95, ending=".95 Charm", units=2, bundle=75.0, threshold=65.0),
            ], [False, True],
        ),
        (
            "high_ticket_input", [
                _offer_candidate("dutch-oven-a", hero=169.99, units=1, bundle=199.99, threshold=180.0),
                _offer_candidate("dutch-oven-b", hero=189.95, ending=".95 Charm", units=2, bundle=219.99, threshold=200.0),
            ], [True, True],
        ),
    ],
)
def test_architect_handles_nontrapped_and_high_ticket_inputs(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    input_fixture: str,
    candidates: list[dict],
    expected_bnpl: list[bool],
) -> None:
    from engines.unit_economics import compute_unit_economics
    import agents.offer_architect as offer_agent

    raw_input = request.getfixturevalue(input_fixture)
    econ = compute_unit_economics(raw_input)
    assert not econ.single_unit_trap
    market = MarketAnalysisOutput.model_validate(load_fixture("market_analysis.json"))
    monkeypatch.setattr(
        offer_agent, "call_structured_llm", lambda *_: _offer_response(*candidates)
    )
    output = offer_agent.run_offer_architect(raw_input, econ, market)
    assert [offer.enable_bnpl for offer in output.candidates] == expected_bnpl
    assert all(offer.check_economics(econ) == [] for offer in output.candidates)


def test_real_market_offer_stress_and_judge_use_only_partition_survivor(
    monkeypatch: pytest.MonkeyPatch,
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
) -> None:
    import agents.market_analyst as market_agent
    import agents.offer_architect as offer_agent
    from agents.pricing_judge import run_pricing_judge

    market_response = _market_response()
    architect_response = _offer_response(
        _offer_candidate("trapped-below-aov", units=9, bundle=42.12, threshold=42.12),
        _offer_candidate(
            "trapped-value-case", hero=10.95, ending=".95 Charm", units=12,
            bundle=64.99, threshold=45.0,
        ),
    )
    monkeypatch.setattr(market_agent, "call_structured_llm", lambda *_: market_response)
    monkeypatch.setattr(offer_agent, "call_structured_llm", lambda *_: architect_response)

    market = market_agent.run_market_analyst(nile_roast_input, unit_econ_nile)
    original_batch = offer_agent.run_offer_architect(nile_roast_input, unit_econ_nile, market)
    eligible, rejected = original_batch.partition_candidates(unit_econ_nile)
    assert len(eligible) == 1
    assert [offer.offer_id for offer, _ in rejected] == ["trapped-below-aov"]
    reports = [run_stress_test(offer, nile_roast_input, unit_econ_nile) for offer in eligible]
    assert len(reports) == 1
    assert reports[0].offer_id == "trapped-value-case"
    assert reports[0].overall_passed

    judge_payloads: list[dict] = []

    def fake_judge(_prompt: str, payload_json: str) -> JudgeDecision:
        judge_payloads.append(json.loads(payload_json))
        return JudgeDecision(
            approved=True,
            selected_offer_id="trapped-value-case",
            revision_feedback_for_architect=None,
            launch_tactic_name=LaunchTactic.FULL_PRICE_SKIMMING,
            approved_max_discount_ceiling_pct=reports[0].max_safe_discount_pct,
            judge_reasoning="Only the partitioned offer was stress tested and approved.",
        )

    monkeypatch.setattr("agents.pricing_judge._invoke_judge_llm", fake_judge)
    verdict = run_pricing_judge(
        unit_economics=unit_econ_nile,
        market_analysis=market,
        offer_candidates=original_batch,
        stress_tests=reports,
    )
    assert verdict.approved and verdict.selected_offer_id == "trapped-value-case"
    payload = judge_payloads[0]
    assert set(payload["market_analysis"]) == MARKET_FIELDS
    assert [row["candidate"]["offer_id"] for row in payload["eligible_offers"]] == [
        "trapped-value-case"
    ]
    assert payload["disqualified_offers_summary"]
    assert "trapped-below-aov" in payload["disqualified_offers_summary"][0]


def test_cards_render_viable_mandatory_checkout_and_recovery_without_offer_state() -> None:
    from streamlit.testing.v1 import AppTest

    def app_for(deliverable: FinalDeliverable):
        serialized = json.dumps(deliverable.model_dump(mode="json"))
        return AppTest.from_string(
            "import json\n"
            "from schemas import FinalDeliverable\n"
            "from ui.decisions_cards import render_decisions_cards\n"
            f"deliverable = FinalDeliverable.model_validate(json.loads({serialized!r}))\n"
            "render_decisions_cards(deliverable)\n"
        ).run()

    viable = FinalDeliverable.model_validate(load_fixture("viable_final_deliverable.json"))
    viable = viable.model_copy(
        update={
            "decision_2_bundle": viable.decision_2_bundle.model_copy(
                update={"is_mandatory_default": True}
            )
        }
    )
    viable_test = app_for(viable)
    visible = "\n".join(
        str(element.value)
        for name in ("title", "header", "subheader", "markdown", "text", "caption", "info")
        for element in viable_test.get(name)
    ).lower()
    assert "mandatory default" in visible
    assert "checkout" in visible
    assert "$10.95" in visible
    assert "offer_nile" not in visible
    assert "single_unit_trap" not in visible

    optional = viable.model_copy(
        update={
            "decision_2_bundle": viable.decision_2_bundle.model_copy(
                update={"is_mandatory_default": False}
            )
        }
    )
    optional_test = app_for(optional)
    optional_text = "\n".join(
        str(element.value)
        for name in ("title", "header", "subheader", "markdown", "text", "caption", "info")
        for element in optional_test.get(name)
    ).lower()
    assert "bundle upsell" in optional_text

    recovery = FinalDeliverable.model_validate(
        load_fixture("nonviable_final_deliverable.json")
    )
    recovery_test = app_for(recovery)
    recovery_text = "\n".join(
        str(element.value)
        for name in ("title", "header", "subheader", "markdown", "text", "caption", "info")
        for element in recovery_test.get(name)
    ).lower()
    assert "no tested offer remains profitable" in recovery_text
    assert "$" not in recovery_text
    assert "offer_" not in recovery_text
    assert "survival_floor_price" not in recovery_text
