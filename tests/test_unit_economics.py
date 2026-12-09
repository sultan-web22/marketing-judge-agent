"""Unit tests for benchmarks.py and Code Engine #1 (engines/unit_economics.py).

All expected numeric values are hand-calculated literals with inline arithmetic.
"""

from copy import deepcopy
from decimal import Decimal

import pytest

from benchmarks import (
    AD_SPIKE_CAC_MULTIPLIER,
    CATEGORY_BENCHMARKS,
    PAYMENT_GATEWAY_FEE_PCT,
    PRESETS,
    get_benchmark,
)
from engines.unit_economics import (
    UnviableUnitEconomicsError,
    compute_unit_economics,
)
from schemas import (
    CompetitorItem,
    NoViableOfferRecovery,
    PricingInput,
    ProductCategory,
    PurchaseFrequency,
    UnitEconomicsResult,
    ValueDriver,
)


def _make_pricing_input(**overrides: object) -> PricingInput:
    """Helper to build valid PricingInput variants for parametrized tests."""
    defaults: dict[str, object] = {
        "product_name": "Test Product",
        "category": ProductCategory.FOOD_BEVERAGE,
        "purchase_frequency": PurchaseFrequency.CONSUMABLE,
        "value_driver": ValueDriver.FUNCTIONAL_UTILITY,
        "units_per_pack_default": 1,
        "landed_cogs_per_unit": 2.50,
        "fulfillment_shipping_per_order": 7.00,
        "expected_return_rate_pct": 2.0,
        "estimated_cac": 12.00,
        "future_wholesale_margin_buffer_pct": 35.0,
        "planned_promo_discount_buffer_pct": 15.0,
        "direct_competitors": [
            CompetitorItem(name="Comp A", price=4.50),
            CompetitorItem(name="Comp B", price=5.00),
            CompetitorItem(name="Comp C", price=5.75),
        ],
        "substitute_alternatives": [],
    }
    defaults.update(overrides)
    return PricingInput(**defaults)


# ==============================================================================
# 1. BENCHMARKS & PRESETS COVERAGE
# ==============================================================================


def test_benchmarks_cover_every_product_category() -> None:
    assert PAYMENT_GATEWAY_FEE_PCT == 2.9
    assert AD_SPIKE_CAC_MULTIPLIER == 1.30
    assert set(CATEGORY_BENCHMARKS.keys()) == set(ProductCategory)
    for category in ProductCategory:
        bm = get_benchmark(category)
        assert 0.0 <= bm.return_rate_pct <= 90.0
        assert bm.cac > 0.0
        assert bm.source_note.strip() != ""


def test_presets_contain_all_three_archetypes() -> None:
    expected_keys = {
        "Specialty Coffee (Nile Roast Cold Brew)",
        "Skincare",
        "High-Ticket Durable",
    }
    assert expected_keys.issubset(set(PRESETS.keys()))
    for name in expected_keys:
        assert isinstance(PRESETS[name], PricingInput)
    # Skincare showcases FR-03 zero-telemetry fallbacks
    assert PRESETS["Skincare"].expected_return_rate_pct is None
    assert PRESETS["Skincare"].estimated_cac is None
    # Nile Roast & High-Ticket Durable keep explicit numbers
    assert PRESETS["Specialty Coffee (Nile Roast Cold Brew)"].expected_return_rate_pct == 2.0
    assert PRESETS["Specialty Coffee (Nile Roast Cold Brew)"].estimated_cac == 12.00
    assert PRESETS["High-Ticket Durable"].expected_return_rate_pct == 8.0
    assert PRESETS["High-Ticket Durable"].estimated_cac == 45.00


# ==============================================================================
# 2. GOLDEN NILE ROAST EXAMPLE (SECTION 6)
# ==============================================================================


def test_golden_nile_roast_to_the_cent(nile_roast_input: PricingInput) -> None:
    res = compute_unit_economics(nile_roast_input)

    # Inputs: C=2.50, S=7.00, r=0.02, f=0.029, w=0.35, CAC=12.00, P_ref=5.00
    # 1 - r - f = 1 - 0.02 - 0.029 = 0.951
    assert res.applied_return_rate_pct == 2.0
    assert res.applied_cac == 12.00
    assert res.assumed_defaults_notes == []
    assert res.payment_gateway_fee_pct == 2.9

    # survival_floor_price = (2.50 + 7.00) / 0.951 = 9.98948475... -> ceil cent 9.99
    assert res.survival_floor_price == 9.99

    # target_retail_price_with_wholesale = 9.99 / (1 - 0.35) = 15.36923077... -> ceil cent 15.37
    assert res.target_retail_price_with_wholesale == 15.37

    # single_unit_contribution_at_floor at P=9.99:
    # 9.99 * (1 - 0.02 - 0.029) - 2.50 - 7.00 - 12.00 = 9.50049 - 21.50 = -11.99951 -> -12.00
    assert res.single_unit_contribution_at_floor == -12.00

    # 1-unit net profit at P_ref=5.00:
    # 5.00 * 0.951 - 2.50 - 7.00 - 12.00 = 4.755 - 21.50 = -16.745 <= 0 -> trap=True
    assert res.single_unit_trap is True

    # minimum_viable_cart_aov = (7.00 + 12.00) / (0.951 - 2.50 / 5.00)
    # = 19.00 / 0.451 = 42.12860310... -> ceil cent 42.13
    assert res.minimum_viable_cart_aov == 42.13

    # recommended_min_bundle_units = ceil(42.13 / 5.00) = ceil(8.426) = 9
    assert res.recommended_min_bundle_units == 9

    # 9 units at P_ref=5.00 (P=45.00):
    # eff_rev = 45.00 * 0.98 = 44.10
    # fees = 45.00 * 0.029 = 1.305
    # costs = 9*2.50 + 7.00 + 1.305 + 12.00 = 42.805
    # net_profit = 44.10 - 42.805 = +1.295 -> round half-up 1.30
    assert res.order_margin_at_bundle == 1.30


# ==============================================================================
# 3. AOV MINIMALITY & BUNDLE-UNIT MINIMALITY (PARAMETRIZED)
# ==============================================================================


@pytest.mark.parametrize(
    "label, cogs, shipping, ret_pct, cac, p_ref, expected_aov, expected_units",
    [
        # Case 1: Nile Roast
        # denom = 0.951 - 2.50/5.00 = 0.451; 19.00/0.451 = 42.1286... -> 42.13; ceil(42.13/5) = 9
        ("nile_roast", 2.50, 7.00, 2.0, 12.00, 5.00, 42.13, 9),
        # Case 2: Exact-cent AOV break-even (verifies +0.01 strict positivity bump)
        # r=7.1%, f=2.9% -> 1-r-f=0.90; C/P_ref = 4/10 = 0.40 -> denom=0.50
        # (S+CAC)/denom = 20.00/0.50 = 40.00 exact (contribution=0) -> bump to 40.01; ceil(40.01/10) = 5
        ("exact_cent_bump", 4.00, 5.00, 7.1, 15.00, 10.00, 40.01, 5),
        # Case 3: High-shipping beverage
        # r=5.0%, f=2.9% -> 1-r-f=0.921; C/P_ref = 1.80/6.00 = 0.30 -> denom=0.621
        # (8.50+18.00)/0.621 = 26.50/0.621 = 42.6731... -> 42.68; ceil(42.68/6.00) = 8
        ("high_shipping_bev", 1.80, 8.50, 5.0, 18.00, 6.00, 42.68, 8),
    ],
)
def test_trapped_aov_and_bundle_units_minimality(
    label: str,
    cogs: float,
    shipping: float,
    ret_pct: float,
    cac: float,
    p_ref: float,
    expected_aov: float,
    expected_units: int,
) -> None:
    inp = _make_pricing_input(
        landed_cogs_per_unit=cogs,
        fulfillment_shipping_per_order=shipping,
        expected_return_rate_pct=ret_pct,
        estimated_cac=cac,
        direct_competitors=[
            CompetitorItem(name="Low", price=round(p_ref * 0.9, 2)),
            CompetitorItem(name="Mid", price=p_ref),
            CompetitorItem(name="High", price=round(p_ref * 1.2, 2)),
        ],
    )
    res = compute_unit_economics(inp)

    assert res.single_unit_trap is True
    assert res.minimum_viable_cart_aov == expected_aov
    assert res.recommended_min_bundle_units == expected_units

    # Independent Decimal check of continuous contribution at AOV vs AOV - 0.01
    d_c = Decimal(str(cogs))
    d_s = Decimal(str(shipping))
    d_r = Decimal(str(ret_pct)) / Decimal("100")
    d_f = Decimal(str(PAYMENT_GATEWAY_FEE_PCT)) / Decimal("100")
    d_cac = Decimal(str(cac))
    d_p_ref = Decimal(str(p_ref))
    d_aov = Decimal(str(res.minimum_viable_cart_aov))
    margin_ratio = Decimal("1") - d_r - d_f - (d_c / d_p_ref)

    contrib_at_aov = d_aov * margin_ratio - (d_s + d_cac)
    contrib_below_aov = (d_aov - Decimal("0.01")) * margin_ratio - (d_s + d_cac)
    assert contrib_at_aov > Decimal("0"), f"{label}: expected > 0 at AOV={d_aov}"
    assert contrib_below_aov <= Decimal("0"), f"{label}: expected <= 0 at AOV-0.01"

    # Bundle-unit minimality: net profit at n units > 0, and at (n - 1) units <= 0
    n = res.recommended_min_bundle_units
    assert n >= 2
    net_at_n = (Decimal(n) * d_p_ref) * (Decimal("1") - d_r - d_f) - (Decimal(n) * d_c + d_s + d_cac)
    net_at_n_minus_1 = (Decimal(n - 1) * d_p_ref) * (Decimal("1") - d_r - d_f) - (
        Decimal(n - 1) * d_c + d_s + d_cac
    )
    assert net_at_n > Decimal("0"), f"{label}: expected net > 0 for n={n}"
    assert net_at_n_minus_1 <= Decimal("0"), f"{label}: expected net <= 0 for n-1={n - 1}"


# ==============================================================================
# 4. NON-TRAP ARCHETYPES (SKINCARE & HIGH-TICKET DURABLE)
# ==============================================================================


def test_non_trap_skincare_archetype(skincare_input: PricingInput) -> None:
    res = compute_unit_economics(skincare_input)

    # FR-03 fallbacks applied for skincare: r=4.0%, CAC=25.00
    assert res.applied_return_rate_pct == 4.0
    assert res.applied_cac == 25.00
    assert len(res.assumed_defaults_notes) == 2

    # 1 - 0.04 - 0.029 = 0.931; direct median = (58 + 62) / 2 = 60.00
    # floor = (8.50 + 6.00) / 0.931 = 14.50 / 0.931 = 15.57465... -> ceil 15.58
    assert res.survival_floor_price == 15.58
    # target = 15.58 / (1 - 0.45) = 15.58 / 0.55 = 28.32727... -> ceil 28.33
    assert res.target_retail_price_with_wholesale == 28.33

    # 1-unit net at P_ref=60.00: 60.00*0.931 - 8.50 - 6.00 - 25.00 = 55.86 - 39.50 = +16.36 > 0
    assert res.single_unit_trap is False
    assert res.minimum_viable_cart_aov is None
    assert res.recommended_min_bundle_units == 1
    assert res.order_margin_at_bundle == 16.36


def test_non_trap_high_ticket_archetype(high_ticket_input: PricingInput) -> None:
    res = compute_unit_economics(high_ticket_input)

    assert res.applied_return_rate_pct == 8.0
    assert res.applied_cac == 45.00
    assert res.assumed_defaults_notes == []

    # 1 - 0.08 - 0.029 = 0.891; direct median = 220.00
    # floor = (42.00 + 18.00) / 0.891 = 60.00 / 0.891 = 67.340067... -> ceil 67.35
    assert res.survival_floor_price == 67.35
    # target = 67.35 / (1 - 0.40) = 67.35 / 0.60 = 112.25 exact
    assert res.target_retail_price_with_wholesale == 112.25

    # 1-unit net at P_ref=220.00: 220.00*0.891 - 42.00 - 18.00 - 45.00 = 196.02 - 105.00 = +91.02 > 0
    assert res.single_unit_trap is False
    assert res.minimum_viable_cart_aov is None
    assert res.recommended_min_bundle_units == 1
    assert res.order_margin_at_bundle == 91.02


# ==============================================================================
# 5. EXACT-ZERO CONTRIBUTION BOUNDARY AT P_REF (<= IN FR-06)
# ==============================================================================


def test_exact_zero_contribution_at_p_ref_triggers_trap() -> None:
    # r=7.1%, f=2.9% -> 1-r-f=0.90; P_ref=20.00; C=3.00, S=5.00, CAC=10.00
    # 1-unit net at P_ref: 20.00 * 0.90 - 3.00 - 5.00 - 10.00 = 18.00 - 18.00 = 0.00 -> trap True
    # denom = 0.90 - 3/20 = 0.75; exact AOV = 15.00 / 0.75 = 20.00 -> bump to 20.01
    # recommended_min_bundle_units = ceil(20.01 / 20.00) = 2
    # 2 units at 20.00 (P=40.00): 40*0.90 - 6 - 5 - 10 = 36 - 21 = +15.00
    inp = _make_pricing_input(
        landed_cogs_per_unit=3.00,
        fulfillment_shipping_per_order=5.00,
        expected_return_rate_pct=7.1,
        estimated_cac=10.00,
        direct_competitors=[
            CompetitorItem(name="Comp 1", price=18.00),
            CompetitorItem(name="Comp 2", price=20.00),
            CompetitorItem(name="Comp 3", price=25.00),
        ],
    )
    res = compute_unit_economics(inp)

    assert res.single_unit_trap is True
    assert res.minimum_viable_cart_aov == 20.01
    assert res.recommended_min_bundle_units == 2
    assert res.order_margin_at_bundle == 15.00


# ==============================================================================
# 6. FR-03 ZERO-TELEMETRY FALLBACKS ACROSS ALL CATEGORIES
# ==============================================================================


@pytest.mark.parametrize("category", list(ProductCategory))
def test_fr03_fallbacks_all_categories(category: ProductCategory) -> None:
    expected_bm = get_benchmark(category)

    # Both omitted -> both defaults applied + 2 notes
    inp_both_none = _make_pricing_input(
        category=category,
        landed_cogs_per_unit=5.00,
        fulfillment_shipping_per_order=5.00,
        expected_return_rate_pct=None,
        estimated_cac=None,
        direct_competitors=[
            CompetitorItem(name="A", price=70.00),
            CompetitorItem(name="B", price=80.00),
            CompetitorItem(name="C", price=90.00),
        ],
    )
    res_both = compute_unit_economics(inp_both_none)
    assert res_both.applied_return_rate_pct == expected_bm.return_rate_pct
    assert res_both.applied_cac == expected_bm.cac
    assert len(res_both.assumed_defaults_notes) == 2
    joined_notes = " ".join(res_both.assumed_defaults_notes).lower()
    assert category.value in joined_notes

    # Only return rate omitted -> 1 note, explicit CAC preserved
    inp_ret_none = inp_both_none.model_copy(update={"estimated_cac": 17.50})
    res_ret = compute_unit_economics(inp_ret_none)
    assert res_ret.applied_return_rate_pct == expected_bm.return_rate_pct
    assert res_ret.applied_cac == 17.50
    assert len(res_ret.assumed_defaults_notes) == 1

    # Only CAC omitted -> 1 note, explicit return rate preserved
    inp_cac_none = inp_both_none.model_copy(update={"expected_return_rate_pct": 11.5})
    res_cac = compute_unit_economics(inp_cac_none)
    assert res_cac.applied_return_rate_pct == 11.5
    assert res_cac.applied_cac == expected_bm.cac
    assert len(res_cac.assumed_defaults_notes) == 1

    # Both explicitly provided -> untouched, no notes
    inp_explicit = inp_both_none.model_copy(
        update={"expected_return_rate_pct": 6.5, "estimated_cac": 22.00}
    )
    res_explicit = compute_unit_economics(inp_explicit)
    assert res_explicit.applied_return_rate_pct == 6.5
    assert res_explicit.applied_cac == 22.00
    assert res_explicit.assumed_defaults_notes == []


# ==============================================================================
# 7. SUBSTITUTE ISOLATION
# ==============================================================================


def test_substitutes_never_affect_median_or_p_ref(nile_roast_input: PricingInput) -> None:
    inp_no_subs = nile_roast_input.model_copy(update={"substitute_alternatives": []})
    inp_extreme_subs = nile_roast_input.model_copy(
        update={
            "substitute_alternatives": [
                CompetitorItem(name="Cheap Sub", price=0.50),
                CompetitorItem(name="Luxury Sub", price=5000.00),
            ]
        }
    )
    res_no_subs = compute_unit_economics(inp_no_subs)
    res_extreme_subs = compute_unit_economics(inp_extreme_subs)

    assert res_no_subs == res_extreme_subs


# ==============================================================================
# 8. UNVIABLE UNIT ECONOMICS ERROR PATHS
# ==============================================================================


@pytest.mark.parametrize("bad_return_rate_pct", [97.1, 98.5])
def test_non_positive_net_take_rate_raises_unviable(bad_return_rate_pct: float) -> None:
    # Unreachable via validated PricingInput (le=90.0), so use model_construct directly.
    # 1 - 0.971 - 0.029 = 0.0; 1 - 0.985 - 0.029 = -0.014
    inp = PricingInput.model_construct(
        product_name="Unviable Return Rate SKU",
        category=ProductCategory.APPAREL,
        purchase_frequency=PurchaseFrequency.ONE_TIME_DURABLE,
        value_driver=ValueDriver.FUNCTIONAL_UTILITY,
        units_per_pack_default=1,
        landed_cogs_per_unit=5.00,
        fulfillment_shipping_per_order=5.00,
        expected_return_rate_pct=bad_return_rate_pct,
        estimated_cac=15.00,
        future_wholesale_margin_buffer_pct=35.0,
        planned_promo_discount_buffer_pct=15.0,
        direct_competitors=[
            CompetitorItem(name="A", price=30.00),
            CompetitorItem(name="B", price=40.00),
            CompetitorItem(name="C", price=50.00),
        ],
        substitute_alternatives=[],
    )
    with pytest.raises(UnviableUnitEconomicsError) as exc_info:
        compute_unit_economics(inp)

    err = exc_info.value
    assert err.required_cogs_reduction_pct is None
    assert err.required_price_note.strip() != ""


@pytest.mark.parametrize(
    "label, cogs, p_ref, ret_pct",
    [
        # m < 0: 5.00 * (1 - 0.02 - 0.029) - 5.00 = 4.755 - 5.00 = -0.245
        ("negative_unit_margin", 5.00, 5.00, 2.0),
        # m == 0 exact: 10.00 * (1 - 0.071 - 0.029) - 9.00 = 9.00 - 9.00 = 0.00
        ("zero_unit_margin", 9.00, 10.00, 7.1),
    ],
)
def test_non_positive_per_unit_contribution_raises_unviable(
    label: str, cogs: float, p_ref: float, ret_pct: float
) -> None:
    inp = _make_pricing_input(
        landed_cogs_per_unit=cogs,
        fulfillment_shipping_per_order=7.00,
        expected_return_rate_pct=ret_pct,
        estimated_cac=12.00,
        direct_competitors=[
            CompetitorItem(name="A", price=p_ref - 0.50),
            CompetitorItem(name="B", price=p_ref),
            CompetitorItem(name="C", price=p_ref + 0.50),
        ],
    )
    with pytest.raises(UnviableUnitEconomicsError) as exc_info:
        compute_unit_economics(inp)

    err = exc_info.value
    assert err.required_cogs_reduction_pct is not None, label
    assert 0.0 < err.required_cogs_reduction_pct <= 100.0, label
    assert err.required_price_note.strip() != "", label

    # Verify compatibility with Member 3's NoViableOfferRecovery schema
    recovery = NoViableOfferRecovery(
        headline_message="Unit economics cannot break even at any bundle size.",
        minimal_adjustment_required=err.required_price_note,
        required_cogs_reduction_pct=err.required_cogs_reduction_pct,
        actionable_next_steps=["Reduce landed COGS or reposition into a higher price tier."],
    )
    assert recovery.required_cogs_reduction_pct == err.required_cogs_reduction_pct


# ==============================================================================
# 9. PURITY, DETERMINISM & SCHEMA ROUND-TRIP
# ==============================================================================


def test_purity_determinism_and_schema_round_trip(
    nile_roast_input: PricingInput,
    skincare_input: PricingInput,
    high_ticket_input: PricingInput,
) -> None:
    for inp in (nile_roast_input, skincare_input, high_ticket_input):
        snapshot = deepcopy(inp.model_dump())
        first = compute_unit_economics(inp)
        second = compute_unit_economics(inp)

        assert inp.model_dump() == snapshot
        assert first == second
        assert UnitEconomicsResult.model_validate(first.model_dump()) == first
