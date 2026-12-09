import pytest
from schemas import (
    CandidateOffer,
    CompetitorItem,
    Decision1HeroPrice,
    Decision2PrimaryBundle,
    Decision3LaunchRulebook,
    FinalDeliverable,
    JudgeDecision,
    MarketAnalysisOutput,
    MarketTier,
    OfferArchitectOutput,
    OfferStressTestReport,
    PricingInput,
    ProductCategory,
    PurchaseFrequency,
    ScenarioName,
    ScenarioResult,
    StressTestTableRow,
    UnitEconomicsResult,
    ValueDriver,
    VanWestendorpBands,
)


# ==============================================================================
# ARCHETYPE 1: TRAPPED CONSUMABLE (Nile Roast Cold Brew)
# Low unit price vs. shipping + CAC -> triggers single_unit_trap = True
# ==============================================================================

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
        expected_return_rate=0.03,
        estimated_cac=14.00,
        future_wholesale_margin_buffer=0.35,
        planned_promo_discount_buffer=0.15,
        competitors=[
            CompetitorItem(name="Wand Bear Cold Brew", price=16.99, is_direct_competitor=True),
            CompetitorItem(name="Chameleon Concentrate", price=14.50, is_direct_competitor=True),
            CompetitorItem(name="Blue Bottle Carton", price=19.00, is_direct_competitor=True),
        ],
    )


@pytest.fixture
def trapped_consumable_unit_econ() -> UnitEconomicsResult:
    return UnitEconomicsResult(
        applied_return_rate=0.03,
        applied_cac=14.00,
        assumed_defaults_notes=[],
        payment_gateway_fee_rate=0.029,
        survival_floor_price=16.50,
        target_retail_price_with_wholesale=25.38,
        single_unit_contribution_at_floor=-9.30,
        single_unit_trap=True,
        minimum_viable_cart_aov=34.00,
        recommended_min_bundle_units=3,
    )


@pytest.fixture
def trapped_consumable_market() -> MarketAnalysisOutput:
    return MarketAnalysisOutput(
        recommended_tier=MarketTier.MID_TIER,
        competitor_price_min=14.50,
        competitor_price_median=16.99,
        competitor_price_max=19.00,
        in_middle_dead_zone=False,
        dead_zone_reasoning="Single-unit price aligns with specialty concentrate band; multi-pack unlocks AOV.",
        van_westendorp=VanWestendorpBands(
            vw_too_cheap=16.51,
            vw_bargain=17.99,
            vw_getting_expensive=21.00,
            vw_too_expensive=24.00,
        ),
        strategic_positioning_notes="Anchor on per-cup cafe savings ($1.12/serving) via 3-pack Starter Bundle.",
    )


# ==============================================================================
# ARCHETYPE 2: MID-TIER SKINCARE (Zero-Telemetry Fallback Test)
# ==============================================================================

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
        expected_return_rate=None,  # Zero-telemetry fallback
        estimated_cac=None,          # Zero-telemetry fallback
        future_wholesale_margin_buffer=0.40,
        planned_promo_discount_buffer=0.15,
        competitors=[
            CompetitorItem(name="Glow Recipe Dew Drops", price=35.00, is_direct_competitor=True),
            CompetitorItem(name="Paula's Choice 10% Niacinamide", price=44.00, is_direct_competitor=True),
            CompetitorItem(name="The Ordinary Niacinamide", price=10.80, is_direct_competitor=False),
        ],
    )


@pytest.fixture
def mid_tier_skincare_unit_econ() -> UnitEconomicsResult:
    return UnitEconomicsResult(
        applied_return_rate=0.08,
        applied_cac=18.00,
        assumed_defaults_notes=[
            "Applied category benchmark return rate of 8.0% for Skincare.",
            "Applied category benchmark blended CAC of $18.00 for Skincare.",
        ],
        payment_gateway_fee_rate=0.029,
        survival_floor_price=32.50,
        target_retail_price_with_wholesale=54.17,
        single_unit_contribution_at_floor=0.45,
        single_unit_trap=False,
        minimum_viable_cart_aov=32.50,
        recommended_min_bundle_units=1,
    )


# ==============================================================================
# ARCHETYPE 3: HIGH-TICKET DURABLE (BNPL Eligible > $75)
# ==============================================================================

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
        expected_return_rate=0.05,
        estimated_cac=38.00,
        future_wholesale_margin_buffer=0.35,
        planned_promo_discount_buffer=0.15,
        competitors=[
            CompetitorItem(name="Lodge Enameled Dutch Oven", price=99.95, is_direct_competitor=True),
            CompetitorItem(name="Misen Dutch Oven", price=165.00, is_direct_competitor=True),
            CompetitorItem(name="Le Creuset Signature", price=420.00, is_direct_competitor=True),
        ],
    )


# ==============================================================================
# CANDIDATE OFFERS & STRESS-TEST REPORTS (PASSING & FAILING)
# ==============================================================================

@pytest.fixture
def valid_and_invalid_candidates() -> OfferArchitectOutput:
    return OfferArchitectOutput(
        candidates=[
            CandidateOffer(
                offer_id="offer_trap_violator",
                hero_unit_price=15.99,  # Violates survival_floor_price (16.50)
                ending_style="charm_99",
                per_use_framing="$1.00 per glass",
                bundle_name="2-Pack Trial",
                bundle_units=2,
                bundle_price=29.99,     # Violates minimum_viable_cart_aov (34.00)
                free_shipping_threshold=35.00,
                enable_bnpl=False,
                merchandising_rationale="Aggressive entry pricing.",
            ),
            CandidateOffer(
                offer_id="offer_approved_3pack",
                hero_unit_price=17.99,  # Above survival_floor_price (16.50)
                ending_style="charm_99",
                per_use_framing="$1.12 per 8oz serving",
                bundle_name="3-Bottle Cold Brew Starter Pack",
                bundle_units=3,
                bundle_price=44.99,     # Exceeds minimum_viable_cart_aov (34.00)
                free_shipping_threshold=40.00,
                enable_bnpl=False,
                merchandising_rationale="3-pack clears shipping and CAC hurdle while staying under $15/bottle.",
            ),
        ]
    )


@pytest.fixture
def mixed_stress_test_reports() -> list[OfferStressTestReport]:
    return [
        OfferStressTestReport(
            offer_id="offer_trap_violator",
            hero_scenarios=[
                ScenarioResult(
                    scenario=ScenarioName.BASE_CASE,
                    effective_revenue=15.99,
                    total_variable_costs=25.43,
                    net_profit_per_order=-9.44,
                    net_margin_pct=-0.59,
                    break_even_roas=0.0,
                    passed=False,
                )
            ],
            bundle_scenarios=[
                ScenarioResult(
                    scenario=ScenarioName.BASE_CASE,
                    effective_revenue=29.99,
                    total_variable_costs=30.77,
                    net_profit_per_order=-0.78,
                    net_margin_pct=-0.026,
                    break_even_roas=0.0,
                    passed=False,
                )
            ],
            max_safe_discount_pct=0.0,
            overall_passed=False,
        ),
        OfferStressTestReport(
            offer_id="offer_approved_3pack",
            hero_scenarios=[
                ScenarioResult(
                    scenario=ScenarioName.BASE_CASE,
                    effective_revenue=17.99,
                    total_variable_costs=25.49,
                    net_profit_per_order=-7.50,
                    net_margin_pct=-0.417,
                    break_even_roas=0.0,
                    passed=False,
                )
            ],
            bundle_scenarios=[
                ScenarioResult(
                    scenario=ScenarioName.BASE_CASE,
                    effective_revenue=44.99,
                    total_variable_costs=36.15,
                    net_profit_per_order=8.84,
                    net_margin_pct=0.196,
                    break_even_roas=1.58,
                    passed=True,
                ),
                ScenarioResult(
                    scenario=ScenarioName.PROMO_CASE,
                    effective_revenue=38.24,
                    total_variable_costs=35.95,
                    net_profit_per_order=2.29,
                    net_margin_pct=0.060,
                    break_even_roas=1.16,
                    passed=True,
                ),
                ScenarioResult(
                    scenario=ScenarioName.AD_SPIKE_CASE,
                    effective_revenue=44.99,
                    total_variable_costs=40.35,
                    net_profit_per_order=4.64,
                    net_margin_pct=0.103,
                    break_even_roas=1.39,
                    passed=True,
                ),
            ],
            max_safe_discount_pct=0.18,
            overall_passed=True,
        ),
    ]


@pytest.fixture
def failing_stress_test_reports() -> list[OfferStressTestReport]:
    return [
        OfferStressTestReport(
            offer_id="offer_trap_violator",
            hero_scenarios=[],
            bundle_scenarios=[],
            max_safe_discount_pct=0.0,
            overall_passed=False,
        ),
        OfferStressTestReport(
            offer_id="offer_approved_3pack",
            hero_scenarios=[],
            bundle_scenarios=[],
            max_safe_discount_pct=0.02,
            overall_passed=False,
        ),
    ]
