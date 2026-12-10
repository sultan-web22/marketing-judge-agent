"""Shared synthetic archetype fixtures using the canonical root schemas."""

from statistics import median

import pytest

from engines.stress_test import run_stress_test
from engines.unit_economics import compute_unit_economics
from schemas import (
    CandidateOffer,
    CompetitorItem,
    DeterministicCompetitorStats,
    MarketAnalysisOutput,
    MarketTier,
    OfferArchitectOutput,
    PriceEndingStyle,
    PricingInput,
    ProductCategory,
    PurchaseFrequency,
    UnitEconomicsResult,
    ValueDriver,
    VanWestendorpBands,
)


def _make_market(inp: PricingInput, econ: UnitEconomicsResult) -> MarketAnalysisOutput:
    prices = sorted(item.price for item in inp.direct_competitors)
    competitor_median = median(prices)
    floor = econ.survival_floor_price
    bands = VanWestendorpBands(
        vw_too_cheap=round(max(floor + 0.01, competitor_median * 0.95), 2),
        vw_bargain=round(max(floor + 1.00, competitor_median), 2),
        vw_getting_expensive=round(max(floor + 2.00, competitor_median * 1.15), 2),
        vw_too_expensive=round(max(floor + 3.00, competitor_median * 1.35), 2),
    )
    return MarketAnalysisOutput(
        recommended_tier=MarketTier.MID_TIER,
        competitor_stats=DeterministicCompetitorStats(
            direct_competitor_price_min=prices[0],
            direct_competitor_price_median=competitor_median,
            direct_competitor_price_max=prices[-1],
        ),
        in_middle_dead_zone=False,
        dead_zone_reasoning="The test fixture supplies direct comparison prices and a floor for contract testing.",
        van_westendorp=bands,
        strategic_positioning_notes="Synthetic heuristic price hypotheses for offline tests.",
    )


def _make_offer(
    offer_id: str,
    hero_price: float,
    bundle_units: int,
    bundle_price: float,
    *,
    ending: PriceEndingStyle = PriceEndingStyle.CHARM_99,
) -> CandidateOffer:
    return CandidateOffer(
        offer_id=offer_id,
        hero_unit_price=hero_price,
        ending_style=ending,
        per_use_framing="Use the supplied pack count as the comparison basis.",
        bundle_name=f"{bundle_units}-Unit Test Bundle",
        bundle_units=bundle_units,
        bundle_price=bundle_price,
        free_shipping_threshold=bundle_price,
        enable_bnpl=False,
        merchandising_rationale="Synthetic offer used to exercise deterministic contract checks.",
    )


@pytest.fixture
def trapped_consumable_input() -> PricingInput:
    return PricingInput(
        product_name="Nile Roast Cold Brew Concentrate (32oz)",
        category=ProductCategory.FOOD_BEVERAGE,
        purchase_frequency=PurchaseFrequency.CONSUMABLE,
        value_driver=ValueDriver.FUNCTIONAL_UTILITY,
        units_per_pack_default=1,
        landed_cogs_per_unit=4.50,
        fulfillment_shipping_per_order=6.00,
        expected_return_rate_pct=3.0,
        estimated_cac=14.00,
        future_wholesale_margin_buffer_pct=35.0,
        planned_promo_discount_buffer_pct=15.0,
        direct_competitors=[
            CompetitorItem(name="Wand Bear Cold Brew", price=16.99),
            CompetitorItem(name="Chameleon Concentrate", price=14.50),
            CompetitorItem(name="Blue Bottle Carton", price=19.00),
        ],
    )


@pytest.fixture
def trapped_consumable_unit_econ(trapped_consumable_input: PricingInput) -> UnitEconomicsResult:
    return compute_unit_economics(trapped_consumable_input)


@pytest.fixture
def trapped_consumable_market(
    trapped_consumable_input: PricingInput,
    trapped_consumable_unit_econ: UnitEconomicsResult,
) -> MarketAnalysisOutput:
    return _make_market(trapped_consumable_input, trapped_consumable_unit_econ)


@pytest.fixture
def mid_tier_skincare_input() -> PricingInput:
    return PricingInput(
        product_name="Niacinamide Barrier Repair Serum",
        category=ProductCategory.SKINCARE,
        purchase_frequency=PurchaseFrequency.CONSUMABLE,
        value_driver=ValueDriver.FUNCTIONAL_UTILITY,
        units_per_pack_default=1,
        landed_cogs_per_unit=6.20,
        fulfillment_shipping_per_order=5.00,
        expected_return_rate_pct=None,
        estimated_cac=None,
        future_wholesale_margin_buffer_pct=40.0,
        planned_promo_discount_buffer_pct=15.0,
        direct_competitors=[
            CompetitorItem(name="Glow Recipe Dew Drops", price=35.00),
            CompetitorItem(name="Paula's Choice 10% Niacinamide", price=44.00),
            CompetitorItem(name="Mid-Tier Barrier Serum", price=58.00),
        ],
        substitute_alternatives=[CompetitorItem(name="The Ordinary Niacinamide", price=10.80)],
    )


@pytest.fixture
def mid_tier_skincare_unit_econ(mid_tier_skincare_input: PricingInput) -> UnitEconomicsResult:
    return compute_unit_economics(mid_tier_skincare_input)


@pytest.fixture
def high_ticket_durable_input() -> PricingInput:
    return PricingInput(
        product_name="Cast Iron Dutch Oven 5.5 Qt",
        category=ProductCategory.HOME_GOODS,
        purchase_frequency=PurchaseFrequency.ONE_TIME_DURABLE,
        value_driver=ValueDriver.EMOTIONAL_STATUS,
        units_per_pack_default=1,
        landed_cogs_per_unit=34.00,
        fulfillment_shipping_per_order=14.00,
        expected_return_rate_pct=5.0,
        estimated_cac=38.00,
        future_wholesale_margin_buffer_pct=35.0,
        planned_promo_discount_buffer_pct=15.0,
        direct_competitors=[
            CompetitorItem(name="Lodge Enameled Dutch Oven", price=99.95),
            CompetitorItem(name="Misen Dutch Oven", price=165.00),
            CompetitorItem(name="Le Creuset Signature", price=420.00),
        ],
    )


@pytest.fixture
def valid_and_invalid_candidates(
    trapped_consumable_unit_econ: UnitEconomicsResult,
) -> OfferArchitectOutput:
    econ = trapped_consumable_unit_econ
    return OfferArchitectOutput(
        candidates=[
            _make_offer(
                "offer_trap_violator",
                round(econ.survival_floor_price - 0.01, 2),
                max(2, econ.recommended_min_bundle_units - 1),
                round(econ.minimum_viable_cart_aov - 0.01, 2),
            ),
            _make_offer(
                "offer_approved_3pack",
                17.99,
                3,
                44.99,
            ),
        ]
    )


@pytest.fixture
def mixed_stress_test_reports(
    trapped_consumable_input: PricingInput,
    trapped_consumable_unit_econ: UnitEconomicsResult,
    valid_and_invalid_candidates: OfferArchitectOutput,
):
    return [
        run_stress_test(offer, trapped_consumable_input, trapped_consumable_unit_econ)
        for offer in valid_and_invalid_candidates.candidates
    ]


@pytest.fixture
def failing_stress_test_reports(
    trapped_consumable_input: PricingInput,
    trapped_consumable_unit_econ: UnitEconomicsResult,
    valid_and_invalid_candidates: OfferArchitectOutput,
):
    # Complete, deterministic scenario reports whose bundle carts lose money.
    failing_candidates = [
        offer.model_copy(update={"bundle_units": 2, "bundle_price": 20.00})
        for offer in valid_and_invalid_candidates.candidates
    ]
    return [
        run_stress_test(offer, trapped_consumable_input, trapped_consumable_unit_econ)
        for offer in failing_candidates
    ]
