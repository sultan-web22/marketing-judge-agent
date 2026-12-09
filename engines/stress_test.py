"""Deterministic Code Engine #2: Offer Stress-Test Engine.

Implements SRS v3.1 FR-11 and NFR-02 using exact ``Decimal`` arithmetic via
Engine #1's shared ``_compute_order_pnl`` helper.

Evaluates three scenarios in fixed order for both hero (n=1) and bundle
(n=bundle_units):
    1. ScenarioName.BASE_CASE: applied CAC, 0% discount.
    2. ScenarioName.PROMO_CASE: price * (1 - promo_buffer/100), fees on discounted price.
    3. ScenarioName.AD_SPIKE_CASE: CAC * AD_SPIKE_CAC_MULTIPLIER (+30%), 0% discount.

Max safe discount ceiling (Base-case CAC, closed form):
    d = 1 - (n * C + S + CAC) / ((1 - r - f) * P)
    clamped to [0, 100], rounded DOWN (ROUND_FLOOR) to 0.1%.
"""

from decimal import Decimal, ROUND_FLOOR
from typing import List

from benchmarks import AD_SPIKE_CAC_MULTIPLIER
from engines.unit_economics import (
    _OrderPnL,
    _compute_order_pnl,
    _round_half_up_cent,
    _to_dec,
)
from schemas import (
    CandidateOffer,
    OfferStressTestReport,
    PricingInput,
    ScenarioName,
    ScenarioResult,
    UnitEconomicsResult,
)

_ONE = Decimal("1")
_ZERO = Decimal("0")
_HUNDRED = Decimal("100")
_TENTH = Decimal("0.1")


def _to_scenario_result(scenario: ScenarioName, pnl: _OrderPnL) -> ScenarioResult:
    """Convert an exact ``_OrderPnL`` into a boundary-rounded ``ScenarioResult``."""
    return ScenarioResult(
        scenario=scenario,
        effective_revenue=float(_round_half_up_cent(pnl.effective_revenue)),
        total_variable_costs=float(_round_half_up_cent(pnl.total_variable_costs)),
        net_profit_per_order=float(_round_half_up_cent(pnl.net_profit)),
        net_margin_pct=float(_round_half_up_cent(pnl.net_margin_pct)),
        break_even_roas=float(_round_half_up_cent(pnl.break_even_roas)),
        passed=pnl.passed,
    )


def _run_three_scenarios(
    *,
    price: Decimal,
    units: int,
    cogs: Decimal,
    shipping: Decimal,
    return_rate_frac: Decimal,
    fee_frac: Decimal,
    cac: Decimal,
    promo_discount_frac: Decimal,
) -> List[ScenarioResult]:
    """Compute Base, Promo, and Ad-Spike scenarios in fixed order."""
    base_pnl = _compute_order_pnl(
        price=price,
        units=units,
        cogs_per_unit=cogs,
        shipping_per_order=shipping,
        return_rate_frac=return_rate_frac,
        fee_frac=fee_frac,
        cac=cac,
    )
    promo_price = price * (_ONE - promo_discount_frac)
    promo_pnl = _compute_order_pnl(
        price=promo_price,
        units=units,
        cogs_per_unit=cogs,
        shipping_per_order=shipping,
        return_rate_frac=return_rate_frac,
        fee_frac=fee_frac,
        cac=cac,
    )
    ad_spike_cac = cac * _to_dec(AD_SPIKE_CAC_MULTIPLIER)
    ad_spike_pnl = _compute_order_pnl(
        price=price,
        units=units,
        cogs_per_unit=cogs,
        shipping_per_order=shipping,
        return_rate_frac=return_rate_frac,
        fee_frac=fee_frac,
        cac=ad_spike_cac,
    )
    return [
        _to_scenario_result(ScenarioName.BASE_CASE, base_pnl),
        _to_scenario_result(ScenarioName.PROMO_CASE, promo_pnl),
        _to_scenario_result(ScenarioName.AD_SPIKE_CASE, ad_spike_pnl),
    ]


def _compute_max_safe_discount_pct(
    *,
    price: Decimal,
    units: int,
    cogs: Decimal,
    shipping: Decimal,
    return_rate_frac: Decimal,
    fee_frac: Decimal,
    cac: Decimal,
) -> Decimal:
    """Compute conservative break-even discount ceiling (0-100%, floored to 0.1%).

    Closed form under Base-case CAC:
        d = 1 - (units * cogs + shipping + cac) / ((1 - r - f) * price)
    """
    denom = (_ONE - return_rate_frac - fee_frac) * price
    if denom <= _ZERO:
        return Decimal("0.0")

    fixed_order_costs = Decimal(units) * cogs + shipping + cac
    raw_pct = (_ONE - (fixed_order_costs / denom)) * _HUNDRED
    clamped = min(_HUNDRED, max(_ZERO, raw_pct))
    return clamped.quantize(_TENTH, rounding=ROUND_FLOOR)


def run_stress_test(
    offer: CandidateOffer,
    inp: PricingInput,
    econ: UnitEconomicsResult,
) -> OfferStressTestReport:
    """Stress-test a candidate offer's hero and bundle prices across 3 scenarios.

    Governing rules:
        - When ``econ.single_unit_trap`` is True: ``max_safe_discount_pct`` and
          ``overall_passed`` are governed solely by the bundle scenarios.
        - Otherwise: ``max_safe_discount_pct = min(hero_max_d, bundle_max_d)``
          and ``overall_passed`` requires all 6 scenarios (hero + bundle) to pass.
    """
    cogs = _to_dec(inp.landed_cogs_per_unit)
    shipping = _to_dec(inp.fulfillment_shipping_per_order)
    return_rate_frac = _to_dec(econ.applied_return_rate_pct) / _HUNDRED
    fee_frac = _to_dec(econ.payment_gateway_fee_pct) / _HUNDRED
    cac = _to_dec(econ.applied_cac)
    promo_discount_frac = _to_dec(inp.planned_promo_discount_buffer_pct) / _HUNDRED

    hero_price = _to_dec(offer.hero_unit_price)
    bundle_price = _to_dec(offer.bundle_price)

    hero_scenarios = _run_three_scenarios(
        price=hero_price,
        units=1,
        cogs=cogs,
        shipping=shipping,
        return_rate_frac=return_rate_frac,
        fee_frac=fee_frac,
        cac=cac,
        promo_discount_frac=promo_discount_frac,
    )
    bundle_scenarios = _run_three_scenarios(
        price=bundle_price,
        units=offer.bundle_units,
        cogs=cogs,
        shipping=shipping,
        return_rate_frac=return_rate_frac,
        fee_frac=fee_frac,
        cac=cac,
        promo_discount_frac=promo_discount_frac,
    )

    hero_max_d = _compute_max_safe_discount_pct(
        price=hero_price,
        units=1,
        cogs=cogs,
        shipping=shipping,
        return_rate_frac=return_rate_frac,
        fee_frac=fee_frac,
        cac=cac,
    )
    bundle_max_d = _compute_max_safe_discount_pct(
        price=bundle_price,
        units=offer.bundle_units,
        cogs=cogs,
        shipping=shipping,
        return_rate_frac=return_rate_frac,
        fee_frac=fee_frac,
        cac=cac,
    )

    if econ.single_unit_trap:
        governing_max_d = bundle_max_d
        overall_passed = all(s.passed for s in bundle_scenarios)
    else:
        governing_max_d = min(hero_max_d, bundle_max_d)
        overall_passed = all(s.passed for s in hero_scenarios) and all(
            s.passed for s in bundle_scenarios
        )

    return OfferStressTestReport(
        offer_id=offer.offer_id,
        hero_scenarios=hero_scenarios,
        bundle_scenarios=bundle_scenarios,
        max_safe_discount_pct=float(governing_max_d),
        overall_passed=overall_passed,
    )
