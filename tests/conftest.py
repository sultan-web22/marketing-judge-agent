"""Shared pytest fixtures and live-LLM guard for deterministic test runs."""

import os
from typing import Callable

import pytest

from engines.unit_economics import compute_unit_economics
from schemas import (
    CandidateOffer,
    CompetitorItem,
    PriceEndingStyle,
    PricingInput,
    ProductCategory,
    PurchaseFrequency,
    UnitEconomicsResult,
    ValueDriver,
)

pytest_plugins = ["tests.confest"]


@pytest.fixture(autouse=True)
def reject_unexpected_live_llm_calls(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    """Block real provider calls in ordinary tests unless explicitly opted in."""
    if os.getenv("RUN_LIVE_LLM") == "1" and request.node.get_closest_marker("live_llm"):
        return

    def fail_live_call(*args: object, **kwargs: object) -> None:
        pytest.fail("Live LLM calls are disabled; set RUN_LIVE_LLM=1 for an explicit smoke test.")

    monkeypatch.setattr("agents.llm_client.get_llm_client", fail_live_call)


# ==============================================================================
# MEMBER 1 FIXTURES
# ==============================================================================


@pytest.fixture
def nile_roast_input() -> PricingInput:
    """Golden trapped-consumable archetype (Section 6: Nile Roast Cold Brew)."""
    return PricingInput(
        product_name="Nile Roast Cold Brew",
        category=ProductCategory.FOOD_BEVERAGE,
        purchase_frequency=PurchaseFrequency.CONSUMABLE,
        value_driver=ValueDriver.FUNCTIONAL_UTILITY,
        units_per_pack_default=1,
        landed_cogs_per_unit=2.50,
        fulfillment_shipping_per_order=7.00,
        expected_return_rate_pct=2.0,
        estimated_cac=12.00,
        future_wholesale_margin_buffer_pct=35.0,
        planned_promo_discount_buffer_pct=15.0,
        direct_competitors=[
            CompetitorItem(name="La Colombe Cold Brew", price=4.50),
            CompetitorItem(name="Chameleon Cold Brew", price=5.00),
            CompetitorItem(name="Blue Bottle Cold Brew", price=5.75),
        ],
        substitute_alternatives=[
            CompetitorItem(name="Starbucks Cafe Iced Coffee", price=6.50),
        ],
    )


@pytest.fixture
def skincare_input() -> PricingInput:
    """Non-trap mid-tier skincare archetype showcasing FR-03 zero-telemetry fallbacks."""
    return PricingInput(
        product_name="Lumina Vitamin C Glow Serum",
        category=ProductCategory.SKINCARE,
        purchase_frequency=PurchaseFrequency.CONSUMABLE,
        value_driver=ValueDriver.EMOTIONAL_STATUS,
        units_per_pack_default=1,
        landed_cogs_per_unit=8.50,
        fulfillment_shipping_per_order=6.00,
        expected_return_rate_pct=None,
        estimated_cac=None,
        future_wholesale_margin_buffer_pct=45.0,
        planned_promo_discount_buffer_pct=15.0,
        direct_competitors=[
            CompetitorItem(name="Naturium Vitamin C Complex", price=44.00),
            CompetitorItem(name="Glow Recipe Guava Vitamin C", price=58.00),
            CompetitorItem(name="Summer Fridays CC Me Serum", price=62.00),
            CompetitorItem(name="Drunk Elephant C-Firma", price=78.00),
        ],
        substitute_alternatives=[
            CompetitorItem(name="Drugstore Niacinamide", price=16.00),
        ],
    )


@pytest.fixture
def high_ticket_input() -> PricingInput:
    """Non-trap high-ticket durable archetype (Cast-Iron Dutch Oven)."""
    return PricingInput(
        product_name="Aether Cast-Iron Dutch Oven",
        category=ProductCategory.HOME_GOODS,
        purchase_frequency=PurchaseFrequency.ONE_TIME_DURABLE,
        value_driver=ValueDriver.EMOTIONAL_STATUS,
        units_per_pack_default=1,
        landed_cogs_per_unit=42.00,
        fulfillment_shipping_per_order=18.00,
        expected_return_rate_pct=8.0,
        estimated_cac=45.00,
        future_wholesale_margin_buffer_pct=40.0,
        planned_promo_discount_buffer_pct=15.0,
        direct_competitors=[
            CompetitorItem(name="Lodge Enameled Dutch Oven", price=110.00),
            CompetitorItem(name="Great Jones The Dutchess", price=220.00),
            CompetitorItem(name="Le Creuset Signature", price=380.00),
        ],
        substitute_alternatives=[
            CompetitorItem(name="Stainless Steel Stockpot", price=75.00),
        ],
    )


@pytest.fixture
def unit_econ_nile(nile_roast_input: PricingInput) -> UnitEconomicsResult:
    """Computed UnitEconomicsResult for the golden Nile Roast input."""
    return compute_unit_economics(nile_roast_input)


@pytest.fixture
def make_offer() -> Callable[..., CandidateOffer]:
    """Factory fixture returning a CandidateOffer defaulting to the golden Nile Roast 12-pack."""

    def _factory(**overrides: object) -> CandidateOffer:
        defaults: dict[str, object] = {
            "offer_id": "offer_nile_12pack",
            "hero_unit_price": 10.99,
            "ending_style": PriceEndingStyle.CHARM_99,
            "per_use_framing": "$4.50 per bottle in 12-pack",
            "bundle_name": "12-Bottle Cold Brew Case",
            "bundle_units": 12,
            "bundle_price": 54.00,
            "free_shipping_threshold": 45.00,
            "enable_bnpl": False,
            "merchandising_rationale": "Case pack clears shipping and CAC while beating cafe prices.",
        }
        defaults.update(overrides)
        return CandidateOffer(**defaults)

    return _factory
