"""Category benchmarks, locked financial constants, and UI presets.

All category benchmarks are illustrative starting placeholders and must be
replaced with sourced industry data before production use.
"""

from dataclasses import dataclass
from typing import Dict

from schemas import (
    CompetitorItem,
    PricingInput,
    ProductCategory,
    PurchaseFrequency,
    ValueDriver,
)

PAYMENT_GATEWAY_FEE_PCT: float = 2.9
AD_SPIKE_CAC_MULTIPLIER: float = 1.30
BREAK_EVEN_ROAS_SENTINEL: float = 999.99


@dataclass(frozen=True)
class CategoryBenchmark:
    """Illustrative default return rate (0-100%) and paid acquisition CAC ($)."""

    return_rate_pct: float
    cac: float
    source_note: str


CATEGORY_BENCHMARKS: Dict[ProductCategory, CategoryBenchmark] = {
    ProductCategory.SKINCARE: CategoryBenchmark(
        return_rate_pct=4.0,
        cac=25.0,
        source_note="Illustrative, replace with sourced numbers (DTC skincare).",
    ),
    ProductCategory.FOOD_BEVERAGE: CategoryBenchmark(
        return_rate_pct=2.0,
        cac=18.0,
        source_note="Illustrative, replace with sourced numbers (DTC food & beverage).",
    ),
    ProductCategory.APPAREL: CategoryBenchmark(
        return_rate_pct=20.0,
        cac=35.0,
        source_note="Illustrative, replace with sourced numbers (DTC apparel).",
    ),
    ProductCategory.SUPPLEMENTS: CategoryBenchmark(
        return_rate_pct=5.0,
        cac=30.0,
        source_note="Illustrative, replace with sourced numbers (DTC supplements).",
    ),
    ProductCategory.HOME_GOODS: CategoryBenchmark(
        return_rate_pct=8.0,
        cac=40.0,
        source_note="Illustrative, replace with sourced numbers (DTC home goods).",
    ),
    ProductCategory.OTHER: CategoryBenchmark(
        return_rate_pct=8.0,
        cac=30.0,
        source_note="Illustrative, replace with sourced numbers (general DTC average).",
    ),
}


def get_benchmark(category: ProductCategory) -> CategoryBenchmark:
    """Return the illustrative category benchmark for ``category``."""
    return CATEGORY_BENCHMARKS[category]


PRESETS: Dict[str, PricingInput] = {
    "Specialty Coffee (Nile Roast Cold Brew)": PricingInput(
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
    ),
    "Skincare": PricingInput(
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
    ),
    "High-Ticket Durable": PricingInput(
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
    ),
}
