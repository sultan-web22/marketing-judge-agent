"""Deterministic Code Engine #1: Unit Economics & Single-Unit Trap Detector.

Implements SRS v3.1 FR-03, FR-05, FR-06, and NFR-02 using exact ``Decimal``
arithmetic internally and rounding only at schema output boundaries.

Shared order P&L model (used by both Engine #1 and Engine #2):
    effective_revenue    = P * (1 - r)
    fees                 = f * P
    total_variable_costs = n * C + S + fees + CAC
    net_profit_per_order = effective_revenue - total_variable_costs
    net_margin_pct       = net_profit / effective_revenue * 100  (0 if rev == 0)
    break_even_roas      = effective_revenue / (effective_revenue - (costs - CAC))
                           (sentinel 999.99 if denominator <= 0)
    passed               = net_profit_per_order > 0
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from typing import Optional, Sequence

from benchmarks import (
    BREAK_EVEN_ROAS_SENTINEL,
    PAYMENT_GATEWAY_FEE_PCT,
    get_benchmark,
)
from schemas import PricingInput, UnitEconomicsResult

_ONE = Decimal("1")
_ZERO = Decimal("0")
_HUNDRED = Decimal("100")
_CENT = Decimal("0.01")
_TENTH = Decimal("0.1")


class UnviableUnitEconomicsError(ValueError):
    """Raised when no price or bundle size can produce positive contribution.

    Attributes:
        required_cogs_reduction_pct: Minimum COGS reduction percentage in
            ``(0.0, 100.0]`` required for positive per-unit contribution, or
            ``None`` when the return + fee take rate itself is non-positive.
        required_price_note: Plain-English explanation for Member 3's
            ``NoViableOfferRecovery`` builder.
    """

    def __init__(
        self,
        message: str,
        *,
        required_cogs_reduction_pct: Optional[float] = None,
        required_price_note: str = "",
    ) -> None:
        super().__init__(message)
        self.required_cogs_reduction_pct = required_cogs_reduction_pct
        self.required_price_note = required_price_note


@dataclass(frozen=True)
class _OrderPnL:
    """Exact Decimal order P&L shared between Engine #1 and Engine #2."""

    effective_revenue: Decimal
    total_variable_costs: Decimal
    net_profit: Decimal
    net_margin_pct: Decimal
    break_even_roas: Decimal
    passed: bool


def _to_dec(value: float | int) -> Decimal:
    """Convert numeric input to ``Decimal`` via ``str`` to avoid binary float drift."""
    return Decimal(str(value))


def _round_half_up_cent(value: Decimal) -> Decimal:
    """Round a ``Decimal`` half-up to two decimal places."""
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


def _round_ceil_cent(value: Decimal) -> Decimal:
    """Round a ``Decimal`` up (conservative ceiling) to the nearest cent."""
    return value.quantize(_CENT, rounding=ROUND_CEILING)


def _decimal_median(values: Sequence[Decimal]) -> Decimal:
    """Compute exact ``Decimal`` median of a non-empty sequence."""
    ordered = sorted(values)
    count = len(ordered)
    mid = count // 2
    if count % 2 == 1:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / Decimal("2")


def _compute_order_pnl(
    *,
    price: Decimal,
    units: int,
    cogs_per_unit: Decimal,
    shipping_per_order: Decimal,
    return_rate_frac: Decimal,
    fee_frac: Decimal,
    cac: Decimal,
) -> _OrderPnL:
    """Compute exact Decimal P&L for an order of ``units`` at total ``price``.

    Formula:
        effective_revenue    = price * (1 - r)
        fees                 = fee_frac * price
        costs_excluding_cac  = units * cogs_per_unit + shipping_per_order + fees
        total_variable_costs = costs_excluding_cac + cac
        net_profit           = effective_revenue - total_variable_costs
        net_margin_pct       = net_profit / effective_revenue * 100 (0 if rev == 0)
        break_even_roas      = effective_revenue / (effective_revenue - costs_excluding_cac)
                               (999.99 sentinel if denominator <= 0)
        passed               = net_profit > 0
    """
    effective_revenue = price * (_ONE - return_rate_frac)
    fees = fee_frac * price
    costs_excluding_cac = Decimal(units) * cogs_per_unit + shipping_per_order + fees
    total_variable_costs = costs_excluding_cac + cac
    net_profit = effective_revenue - total_variable_costs

    if effective_revenue == _ZERO:
        net_margin_pct = _ZERO
    else:
        net_margin_pct = (net_profit / effective_revenue) * _HUNDRED

    roas_denominator = effective_revenue - costs_excluding_cac
    if roas_denominator <= _ZERO:
        break_even_roas = _to_dec(BREAK_EVEN_ROAS_SENTINEL)
    else:
        break_even_roas = effective_revenue / roas_denominator

    return _OrderPnL(
        effective_revenue=effective_revenue,
        total_variable_costs=total_variable_costs,
        net_profit=net_profit,
        net_margin_pct=net_margin_pct,
        break_even_roas=break_even_roas,
        passed=net_profit > _ZERO,
    )


def compute_unit_economics(inp: PricingInput) -> UnitEconomicsResult:
    """Compute survival floor, wholesale target, and single-unit trap diagnostics.

    Locked formulas (``r = return_rate/100``, ``f = fee_pct/100``, ``w = wholesale/100``):
        survival_floor_price = ceil_cent((C + S) / ((1 - r) - f))
        target_retail_price_with_wholesale = ceil_cent(survival_floor_price / (1 - w))
        P_ref = median(direct_competitors prices)  # substitutes excluded
        single_unit_contribution_at_floor = net_profit(1 unit at survival_floor_price)
        single_unit_trap = net_profit(1 unit at P_ref) <= 0
        If trapped:
            m = P_ref * (1 - r - f) - C  (raises UnviableUnitEconomicsError if m <= 0)
            minimum_viable_cart_aov = ceil_cent((S + CAC) / (1 - r - f - C / P_ref))
                (+ $0.01 if continuous contribution at that cent is still <= 0)
            recommended_min_bundle_units = max(2, ceil(minimum_viable_cart_aov / P_ref))
            order_margin_at_bundle = net_profit(recommended_min_bundle_units at P_ref each)
        Else:
            minimum_viable_cart_aov = None
            recommended_min_bundle_units = 1
            order_margin_at_bundle = net_profit(1 unit at P_ref)
    """
    benchmark = get_benchmark(inp.category)
    assumed_notes: list[str] = []

    if inp.expected_return_rate_pct is None:
        applied_return_rate_pct = benchmark.return_rate_pct
        assumed_notes.append(
            f"Return rate not provided: assumed {applied_return_rate_pct:.1f}% "
            f"({inp.category.value} benchmark)."
        )
    else:
        applied_return_rate_pct = inp.expected_return_rate_pct

    if inp.estimated_cac is None:
        applied_cac = benchmark.cac
        assumed_notes.append(
            f"Estimated CAC not provided: assumed ${applied_cac:.2f} "
            f"({inp.category.value} benchmark)."
        )
    else:
        applied_cac = inp.estimated_cac

    r = _to_dec(applied_return_rate_pct) / _HUNDRED
    f = _to_dec(PAYMENT_GATEWAY_FEE_PCT) / _HUNDRED
    w = _to_dec(inp.future_wholesale_margin_buffer_pct) / _HUNDRED
    cogs = _to_dec(inp.landed_cogs_per_unit)
    shipping = _to_dec(inp.fulfillment_shipping_per_order)
    cac = _to_dec(applied_cac)

    net_take_rate = (_ONE - r) - f
    if net_take_rate <= _ZERO:
        raise UnviableUnitEconomicsError(
            "Net revenue take rate (1 - return_rate - gateway_fee) is non-positive.",
            required_cogs_reduction_pct=None,
            required_price_note=(
                f"Return rate ({applied_return_rate_pct:.1f}%) plus payment fee "
                f"({PAYMENT_GATEWAY_FEE_PCT:.1f}%) leaves no positive net take rate; "
                "reduce expected returns before setting a retail price."
            ),
        )

    survival_floor_dec = _round_ceil_cent((cogs + shipping) / net_take_rate)
    target_retail_dec = _round_ceil_cent(survival_floor_dec / (_ONE - w))

    direct_prices = [_to_dec(item.price) for item in inp.direct_competitors]
    p_ref = _decimal_median(direct_prices)

    floor_pnl = _compute_order_pnl(
        price=survival_floor_dec,
        units=1,
        cogs_per_unit=cogs,
        shipping_per_order=shipping,
        return_rate_frac=r,
        fee_frac=f,
        cac=cac,
    )
    single_at_ref_pnl = _compute_order_pnl(
        price=p_ref,
        units=1,
        cogs_per_unit=cogs,
        shipping_per_order=shipping,
        return_rate_frac=r,
        fee_frac=f,
        cac=cac,
    )

    single_unit_trap = single_at_ref_pnl.net_profit <= _ZERO

    if single_unit_trap:
        per_unit_contribution = p_ref * net_take_rate - cogs
        if per_unit_contribution <= _ZERO:
            # Strict positive per-unit contribution requires COGS <= P_ref*(1-r-f) - $0.01
            target_cogs = p_ref * net_take_rate - _CENT
            raw_reduction_pct = ((cogs - target_cogs) / cogs) * _HUNDRED
            clamped_reduction = min(
                _HUNDRED,
                max(_TENTH, raw_reduction_pct.quantize(_TENTH, rounding=ROUND_CEILING)),
            )
            min_unit_price = _round_ceil_cent((cogs + _CENT) / net_take_rate)
            raise UnviableUnitEconomicsError(
                "Per-unit contribution before shipping and CAC is non-positive; "
                "no bundle size can achieve profitability at the market median price.",
                required_cogs_reduction_pct=float(clamped_reduction),
                required_price_note=(
                    f"At market median price ${p_ref:.2f}, per-unit contribution is "
                    f"${per_unit_contribution:.2f} (<= $0). Reduce landed COGS by at least "
                    f"{clamped_reduction:.1f}% or price above ${min_unit_price:.2f} per unit."
                ),
            )

        margin_ratio = net_take_rate - (cogs / p_ref)
        aov_dec = _round_ceil_cent((shipping + cac) / margin_ratio)
        if aov_dec * margin_ratio - (shipping + cac) <= _ZERO:
            aov_dec += _CENT

        quotient, remainder = divmod(aov_dec, p_ref)
        recommended_min_bundle_units = max(2, int(quotient) + (1 if remainder > _ZERO else 0))

        bundle_pnl = _compute_order_pnl(
            price=p_ref * Decimal(recommended_min_bundle_units),
            units=recommended_min_bundle_units,
            cogs_per_unit=cogs,
            shipping_per_order=shipping,
            return_rate_frac=r,
            fee_frac=f,
            cac=cac,
        )
        minimum_viable_cart_aov: Optional[float] = float(aov_dec)
        order_margin_at_bundle = float(_round_half_up_cent(bundle_pnl.net_profit))
    else:
        minimum_viable_cart_aov = None
        recommended_min_bundle_units = 1
        order_margin_at_bundle = float(_round_half_up_cent(single_at_ref_pnl.net_profit))

    return UnitEconomicsResult(
        applied_return_rate_pct=float(_round_half_up_cent(_to_dec(applied_return_rate_pct))),
        applied_cac=float(_round_half_up_cent(cac)),
        assumed_defaults_notes=assumed_notes,
        payment_gateway_fee_pct=PAYMENT_GATEWAY_FEE_PCT,
        survival_floor_price=float(survival_floor_dec),
        target_retail_price_with_wholesale=float(target_retail_dec),
        single_unit_contribution_at_floor=float(_round_half_up_cent(floor_pnl.net_profit)),
        order_margin_at_bundle=order_margin_at_bundle,
        single_unit_trap=single_unit_trap,
        minimum_viable_cart_aov=minimum_viable_cart_aov,
        recommended_min_bundle_units=recommended_min_bundle_units,
    )
