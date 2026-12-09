"""Unit tests for Code Engine #2 (engines/stress_test.py).

All expected numeric values are hand-calculated literals with inline arithmetic.
"""

from copy import deepcopy
from decimal import Decimal
from typing import Callable

import pytest

from benchmarks import BREAK_EVEN_ROAS_SENTINEL, PAYMENT_GATEWAY_FEE_PCT
from engines.stress_test import run_stress_test
from engines.unit_economics import _compute_order_pnl, compute_unit_economics
from schemas import (
    CandidateOffer,
    CompetitorItem,
    JudgeDecision,
    LaunchTactic,
    OfferStressTestReport,
    PricingInput,
    ProductCategory,
    PurchaseFrequency,
    ScenarioName,
    UnitEconomicsResult,
    ValueDriver,
)


# ==============================================================================
# 1. GOLDEN NILE ROAST BUNDLE (SECTION 6)
# ==============================================================================


def test_golden_nile_roast_bundle_all_scenarios(
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
    make_offer: Callable[..., CandidateOffer],
) -> None:
    # Default make_offer() is 12 units at $54.00, hero at $10.99
    offer = make_offer()
    report = run_stress_test(offer, nile_roast_input, unit_econ_nile)

    assert report.offer_id == "offer_nile_12pack"
    assert len(report.hero_scenarios) == 3
    assert len(report.bundle_scenarios) == 3

    expected_order = [
        ScenarioName.BASE_CASE,
        ScenarioName.PROMO_CASE,
        ScenarioName.AD_SPIKE_CASE,
    ]
    assert [s.scenario for s in report.hero_scenarios] == expected_order
    assert [s.scenario for s in report.bundle_scenarios] == expected_order

    base, promo, ad_spike = report.bundle_scenarios

    # --- Base Case: P=54.00, n=12, C=2.50, S=7.00, r=0.02, f=0.029, CAC=12.00 ---
    # eff_rev = 54.00 * 0.98 = 52.92
    # fees = 54.00 * 0.029 = 1.566
    # costs = 12*2.50 + 7.00 + 1.566 + 12.00 = 50.566 -> 50.57
    # net = 52.92 - 50.566 = +2.354 -> 2.35
    # margin_pct = 2.354 / 52.92 * 100 = 4.4482237... -> 4.45
    # break_even_roas = 52.92 / (52.92 - 38.566) = 52.92 / 14.354 = 3.6867772... -> 3.69
    assert base.effective_revenue == 52.92
    assert base.total_variable_costs == 50.57
    assert base.net_profit_per_order == 2.35
    assert base.net_margin_pct == 4.45
    assert base.break_even_roas == 3.69
    assert base.passed is True

    # --- Promo Case (15% off): P_disc = 54.00 * 0.85 = 45.90 ---
    # eff_rev = 45.90 * 0.98 = 44.982 -> 44.98
    # fees = 45.90 * 0.029 = 1.3311
    # costs = 30.00 + 7.00 + 1.3311 + 12.00 = 50.3311 -> 50.33
    # net = 44.982 - 50.3311 = -5.3491 -> -5.35
    # margin_pct = -5.3491 / 44.982 * 100 = -11.8916455... -> -11.89
    # break_even_roas = 44.982 / (44.982 - 38.3311) = 44.982 / 6.6509 = 6.7632952... -> 6.76
    assert promo.effective_revenue == 44.98
    assert promo.total_variable_costs == 50.33
    assert promo.net_profit_per_order == -5.35
    assert promo.net_margin_pct == -11.89
    assert promo.break_even_roas == 6.76
    assert promo.passed is False

    # --- Ad-Spike Case (+30% CAC): CAC = 12.00 * 1.30 = 15.60 ---
    # eff_rev = 52.92
    # costs = 30.00 + 7.00 + 1.566 + 15.60 = 54.166 -> 54.17
    # net = 52.92 - 54.166 = -1.246 -> -1.25
    # margin_pct = -1.246 / 52.92 * 100 = -2.3544973... -> -2.35
    # break_even_roas = 52.92 / (52.92 - 38.566) = 3.6867772... -> 3.69
    assert ad_spike.effective_revenue == 52.92
    assert ad_spike.total_variable_costs == 54.17
    assert ad_spike.net_profit_per_order == -1.25
    assert ad_spike.net_margin_pct == -2.35
    assert ad_spike.break_even_roas == 3.69
    assert ad_spike.passed is False

    # max_safe_discount_pct = 1 - (12*2.50 + 7.00 + 12.00) / (0.951 * 54.00)
    # = 1 - 49.00 / 51.354 = 0.045838688... = 4.5838...% -> floor to 0.1 = 4.5
    assert report.max_safe_discount_pct == 4.5
    assert report.overall_passed is False


# ==============================================================================
# 2. MAX SAFE DISCOUNT BOUNDARY & CLAMP TO ZERO
# ==============================================================================


def test_max_safe_discount_boundary_and_clamp(
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
    make_offer: Callable[..., CandidateOffer],
) -> None:
    # 1. Profitable bundle (Nile Roast 12-pack at $54.00 -> 4.5%)
    offer = make_offer()
    report = run_stress_test(offer, nile_roast_input, unit_econ_nile)
    d_max = Decimal(str(report.max_safe_discount_pct)) / Decimal("100")
    d_over = (Decimal(str(report.max_safe_discount_pct)) + Decimal("0.1")) / Decimal("100")

    r = Decimal("0.02")
    f = Decimal(str(PAYMENT_GATEWAY_FEE_PCT)) / Decimal("100")
    price = Decimal("54.00")
    costs_fixed = Decimal("12") * Decimal("2.50") + Decimal("7.00") + Decimal("12.00")

    net_at_d = price * (Decimal("1") - d_max) * (Decimal("1") - r - f) - costs_fixed
    net_at_d_over = price * (Decimal("1") - d_over) * (Decimal("1") - r - f) - costs_fixed
    assert net_at_d >= Decimal("0")
    assert net_at_d_over < Decimal("0")

    # 2. Underwater base case (bundle at $40.00 -> base net < 0) clamps to 0.0
    underwater_offer = make_offer(offer_id="offer_underwater", bundle_price=40.00)
    underwater_report = run_stress_test(underwater_offer, nile_roast_input, unit_econ_nile)
    assert underwater_report.max_safe_discount_pct == 0.0
    assert underwater_report.overall_passed is False


def test_max_safe_discount_exact_tenth_boundary(
    make_offer: Callable[..., CandidateOffer],
) -> None:
    # Construct exact 10.0% hero break-even discount:
    # r=7.1%, f=2.9% -> 1-r-f=0.90; C=45.00, S=16.00, CAC=20.00 -> fixed=81.00
    # Hero P=100.00 -> d = 1 - 81.00 / (0.90 * 100.00) = 0.10 = 10.0% exact
    # Bundle n=2, P=200.00 -> fixed=126.00 -> d = 1 - 126.00 / 180.00 = 30.0%
    inp = PricingInput(
        product_name="Exact Tenth SKU",
        category=ProductCategory.HOME_GOODS,
        purchase_frequency=PurchaseFrequency.ONE_TIME_DURABLE,
        value_driver=ValueDriver.FUNCTIONAL_UTILITY,
        units_per_pack_default=1,
        landed_cogs_per_unit=45.00,
        fulfillment_shipping_per_order=16.00,
        expected_return_rate_pct=7.1,
        estimated_cac=20.00,
        future_wholesale_margin_buffer_pct=35.0,
        planned_promo_discount_buffer_pct=15.0,
        direct_competitors=[
            CompetitorItem(name="A", price=90.00),
            CompetitorItem(name="B", price=100.00),
            CompetitorItem(name="C", price=110.00),
        ],
    )
    econ = compute_unit_economics(inp)
    assert econ.single_unit_trap is False

    offer = make_offer(
        offer_id="offer_exact_tenth",
        hero_unit_price=100.00,
        bundle_units=2,
        bundle_price=200.00,
    )
    report = run_stress_test(offer, inp, econ)
    assert report.max_safe_discount_pct == 10.0

    # At 10.0%: net == 0.00; at 10.1%: net == -0.09 < 0
    net_at_10 = Decimal("100.00") * Decimal("0.90") * Decimal("0.90") - Decimal("81.00")
    net_at_10_1 = Decimal("100.00") * Decimal("0.899") * Decimal("0.90") - Decimal("81.00")
    assert net_at_10 == Decimal("0")
    assert net_at_10_1 < Decimal("0")


# ==============================================================================
# 3. TRAP VS NON-TRAP GOVERNING RULES
# ==============================================================================


def test_trapped_offer_governed_solely_by_bundle(
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
    make_offer: Callable[..., CandidateOffer],
) -> None:
    # Hero ($10.99) loses money on every scenario (trapped consumable),
    # while 12-pack at $70.00 passes Base (+17.57), Promo 15% (+7.58), Ad-Spike (+13.97).
    # Bundle max safe discount: 1 - 49.00 / (0.951 * 70.00) = 1 - 49/66.57 = 26.39327% -> 26.3
    offer = make_offer(
        offer_id="offer_trapped_winner",
        hero_unit_price=10.99,
        bundle_units=12,
        bundle_price=70.00,
    )
    report = run_stress_test(offer, nile_roast_input, unit_econ_nile)

    assert all(not s.passed for s in report.hero_scenarios)
    assert all(s.passed for s in report.bundle_scenarios)
    assert report.overall_passed is True
    assert report.max_safe_discount_pct == 26.3


def test_non_trap_governing_uses_min_and_all_six_scenarios(
    skincare_input: PricingInput,
    make_offer: Callable[..., CandidateOffer],
) -> None:
    econ = compute_unit_economics(skincare_input)
    assert econ.single_unit_trap is False

    # Case A: Bundle tighter than hero (both pass all 3 scenarios)
    # Hero P=65.00 -> d_hero = 1 - 39.50 / (0.931 * 65.00) = 34.7269% -> 34.7
    # Bundle n=3, P=75.00 -> d_bundle = 1 - 56.50 / (0.931 * 75.00) = 19.0834% -> 19.0
    offer_bundle_tight = make_offer(
        offer_id="offer_bundle_tight",
        hero_unit_price=65.00,
        bundle_units=3,
        bundle_price=75.00,
    )
    rep_a = run_stress_test(offer_bundle_tight, skincare_input, econ)
    assert rep_a.overall_passed is True
    assert rep_a.max_safe_discount_pct == 19.0

    # Case B: Hero tighter than bundle (both pass all 3 scenarios)
    # Hero P=55.00 -> d_hero = 1 - 39.50 / (0.931 * 55.00) = 22.8590% -> 22.8
    # Bundle n=2, P=100.00 -> d_bundle = 1 - 48.00 / (0.931 * 100.00) = 48.4425% -> 48.4
    offer_hero_tight = make_offer(
        offer_id="offer_hero_tight",
        hero_unit_price=55.00,
        bundle_units=2,
        bundle_price=100.00,
    )
    rep_b = run_stress_test(offer_hero_tight, skincare_input, econ)
    assert rep_b.overall_passed is True
    assert rep_b.max_safe_discount_pct == 22.8

    # Case C: Bundle passes all 3, hero fails Promo & Ad-Spike -> overall_passed False
    # Hero P=46.00 -> Base: 42.826 - 39.50 = +3.33; Promo 15%: 36.4021 - 39.50 = -3.10
    offer_hero_fails = make_offer(
        offer_id="offer_hero_fails_promo",
        hero_unit_price=46.00,
        bundle_units=2,
        bundle_price=100.00,
    )
    rep_c = run_stress_test(offer_hero_fails, skincare_input, econ)
    assert all(s.passed for s in rep_c.bundle_scenarios)
    assert rep_c.hero_scenarios[0].passed is True
    assert rep_c.hero_scenarios[1].passed is False
    assert rep_c.overall_passed is False


# ==============================================================================
# 4. PROMO BUFFER (15% VS 20%) & AD-SPIKE (+30% CAC)
# ==============================================================================


def test_promo_buffer_respects_input_and_ad_spike_adds_30_pct_cac(
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
    make_offer: Callable[..., CandidateOffer],
) -> None:
    offer = make_offer()
    rep_15 = run_stress_test(offer, nile_roast_input, unit_econ_nile)

    inp_20 = nile_roast_input.model_copy(update={"planned_promo_discount_buffer_pct": 20.0})
    econ_20 = compute_unit_economics(inp_20)
    rep_20 = run_stress_test(offer, inp_20, econ_20)

    # Promo 20% on $54.00 -> P_disc = $43.20
    # eff_rev = 43.20 * 0.98 = 42.336 -> 42.34
    # fees = 43.20 * 0.029 = 1.2528
    # costs = 30.00 + 7.00 + 1.2528 + 12.00 = 50.2528 -> 50.25
    # net = 42.336 - 50.2528 = -7.9168 -> -7.92
    promo_15 = rep_15.bundle_scenarios[1]
    promo_20 = rep_20.bundle_scenarios[1]
    assert promo_15.effective_revenue == 44.98
    assert promo_20.effective_revenue == 42.34
    assert promo_20.total_variable_costs == 50.25
    assert promo_20.net_profit_per_order == -7.92

    # Ad-Spike CAC = 12.00 * 1.30 = 15.60 (+3.60 over Base Case)
    base_15 = rep_15.bundle_scenarios[0]
    ad_15 = rep_15.bundle_scenarios[2]
    assert round(ad_15.total_variable_costs - base_15.total_variable_costs, 2) == 3.60
    assert round(base_15.net_profit_per_order - ad_15.net_profit_per_order, 2) == 3.60


# ==============================================================================
# 5. BREAK-EVEN ROAS SENTINEL & ZERO-REVENUE MARGIN GUARD
# ==============================================================================


def test_break_even_roas_sentinel_negative_and_zero_denominator(
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
    make_offer: Callable[..., CandidateOffer],
) -> None:
    # Negative denominator: hero P=5.00 on Nile Roast
    # eff_rev = 4.90; costs_ex_cac = 2.50 + 7.00 + 0.145 = 9.645 -> denom = -4.745 <= 0
    offer_neg = make_offer(hero_unit_price=5.00)
    rep_neg = run_stress_test(offer_neg, nile_roast_input, unit_econ_nile)
    assert rep_neg.hero_scenarios[0].break_even_roas == BREAK_EVEN_ROAS_SENTINEL

    # Exact zero denominator: r=7.1%, f=2.9% (1-r-f=0.90), C=4.00, S=5.00, P=10.00
    # eff_rev = 9.29, fees = 0.29, costs_ex_cac = 4 + 5 + 0.29 = 9.29 -> denom = 0.00
    pnl_zero_denom = _compute_order_pnl(
        price=Decimal("10.00"),
        units=1,
        cogs_per_unit=Decimal("4.00"),
        shipping_per_order=Decimal("5.00"),
        return_rate_frac=Decimal("0.071"),
        fee_frac=Decimal("0.029"),
        cac=Decimal("15.00"),
    )
    assert pnl_zero_denom.break_even_roas == Decimal(str(BREAK_EVEN_ROAS_SENTINEL))


def test_zero_revenue_margin_guard_via_helper_and_model_construct(
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
    make_offer: Callable[..., CandidateOffer],
) -> None:
    # 1. Direct private helper check with price=0
    pnl_zero = _compute_order_pnl(
        price=Decimal("0"),
        units=1,
        cogs_per_unit=Decimal("2.50"),
        shipping_per_order=Decimal("7.00"),
        return_rate_frac=Decimal("0.02"),
        fee_frac=Decimal("0.029"),
        cac=Decimal("12.00"),
    )
    assert pnl_zero.effective_revenue == Decimal("0")
    assert pnl_zero.net_margin_pct == Decimal("0")
    assert pnl_zero.break_even_roas == Decimal(str(BREAK_EVEN_ROAS_SENTINEL))
    assert pnl_zero.passed is False

    # 2. Via CandidateOffer.model_construct (hero_unit_price=0.0 bypasses gt=0)
    base_offer = make_offer()
    zero_hero_offer = CandidateOffer.model_construct(
        **{**base_offer.model_dump(), "hero_unit_price": 0.0}
    )
    report = run_stress_test(zero_hero_offer, nile_roast_input, unit_econ_nile)
    hero_base = report.hero_scenarios[0]
    assert hero_base.effective_revenue == 0.0
    assert hero_base.net_margin_pct == 0.0
    assert hero_base.break_even_roas == BREAK_EVEN_ROAS_SENTINEL
    assert hero_base.passed is False


# ==============================================================================
# 6. CROSS-CONTRACT: JudgeDecision.enforce_discount_ceiling
# ==============================================================================


def test_cross_contract_judge_enforce_discount_ceiling(
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
    make_offer: Callable[..., CandidateOffer],
) -> None:
    report = run_stress_test(make_offer(), nile_roast_input, unit_econ_nile)
    assert report.max_safe_discount_pct == 4.5

    # Ceiling strictly above -> raises ValueError
    bad_judge = JudgeDecision(
        approved=True,
        selected_offer_id=report.offer_id,
        launch_tactic_name=LaunchTactic.WELCOME_CODE_PENETRATION,
        approved_max_discount_ceiling_pct=5.0,
        judge_reasoning="Over-generous welcome discount.",
    )
    with pytest.raises(ValueError, match="exceeds deterministic max_safe_discount_pct"):
        bad_judge.enforce_discount_ceiling(report)

    # Ceiling equal -> OK
    equal_judge = bad_judge.model_copy(
        update={"approved_max_discount_ceiling_pct": report.max_safe_discount_pct}
    )
    equal_judge.enforce_discount_ceiling(report)

    # Ceiling below -> OK
    safe_judge = bad_judge.model_copy(update={"approved_max_discount_ceiling_pct": 2.0})
    safe_judge.enforce_discount_ceiling(report)


# ==============================================================================
# 7. PURITY & SCHEMA ROUND-TRIP
# ==============================================================================


def test_stress_test_purity_and_schema_round_trip(
    nile_roast_input: PricingInput,
    unit_econ_nile: UnitEconomicsResult,
    make_offer: Callable[..., CandidateOffer],
) -> None:
    offer = make_offer()
    offer_snap = deepcopy(offer.model_dump())
    inp_snap = deepcopy(nile_roast_input.model_dump())
    econ_snap = deepcopy(unit_econ_nile.model_dump())

    first = run_stress_test(offer, nile_roast_input, unit_econ_nile)
    second = run_stress_test(offer, nile_roast_input, unit_econ_nile)

    assert offer.model_dump() == offer_snap
    assert nile_roast_input.model_dump() == inp_snap
    assert unit_econ_nile.model_dump() == econ_snap
    assert first == second
    assert OfferStressTestReport.model_validate(first.model_dump()) == first
