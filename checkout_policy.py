"""Shared checkout policy for offer proposals and founder reports."""

from decimal import Decimal

BNPL_CART_MINIMUM = Decimal("75.00")


def qualifies_for_installments(bundle_price: float) -> bool:
    """A primary cart at or above the inclusive cutoff qualifies."""
    price = Decimal(str(bundle_price))
    return price.is_finite() and price >= BNPL_CART_MINIMUM
