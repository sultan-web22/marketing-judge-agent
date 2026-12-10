"""Streamlit sidebar input form for collecting validated PricingInput data.

Implements SRS v3.1 FR-01 through FR-04 and NFR-01 (collects raw user inputs
only; computes or displays zero derived pricing metrics).
"""

from pathlib import Path
import sys
from typing import Any, Dict, List, Mapping, MutableMapping, Optional

from pydantic import ValidationError
import streamlit as st

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from benchmarks import PRESETS
from schemas import (
    PricingInput,
    ProductCategory,
    PurchaseFrequency,
    ValueDriver,
)

_STATE_PREFIX = "pricing_form_"
_MIN_DIRECT_COMPETITORS = 3
_MAX_DIRECT_COMPETITORS = 5
_MAX_SUBSTITUTES = 5

_CATEGORY_LABELS: Dict[ProductCategory, str] = {
    ProductCategory.SKINCARE: "Skincare",
    ProductCategory.FOOD_BEVERAGE: "Food & Beverage",
    ProductCategory.APPAREL: "Apparel",
    ProductCategory.SUPPLEMENTS: "Supplements",
    ProductCategory.HOME_GOODS: "Home Goods",
    ProductCategory.OTHER: "Other",
}

_FREQUENCY_LABELS: Dict[PurchaseFrequency, str] = {
    PurchaseFrequency.CONSUMABLE: "Consumable (Repeat Purchase)",
    PurchaseFrequency.ONE_TIME_DURABLE: "One-Time Durable",
}

_VALUE_DRIVER_LABELS: Dict[ValueDriver, str] = {
    ValueDriver.FUNCTIONAL_UTILITY: "Functional Utility",
    ValueDriver.EMOTIONAL_STATUS: "Emotional / Status",
}

_FIELD_LABELS: Dict[str, str] = {
    "product_name": "Product Name",
    "category": "Product Category",
    "purchase_frequency": "Purchase Frequency",
    "value_driver": "Primary Value Driver",
    "units_per_pack_default": "Default Units per Pack",
    "landed_cogs_per_unit": "Landed COGS per Unit ($)",
    "fulfillment_shipping_per_order": "Fulfillment & Shipping per Order ($)",
    "expected_return_rate_pct": "Expected Return Rate (%)",
    "estimated_cac": "Estimated Paid CAC ($)",
    "future_wholesale_margin_buffer_pct": "Future Wholesale Margin Buffer (%)",
    "planned_promo_discount_buffer_pct": "Planned Promo Discount Buffer (%)",
    "direct_competitors": "Direct Competitors",
    "substitute_alternatives": "Substitute Alternatives",
}


def _key(name: str) -> str:
    """Return a namespaced session_state key for this form."""
    return f"{_STATE_PREFIX}{name}"


def init_form_state(state: MutableMapping[str, Any]) -> None:
    """Initialize default sidebar form state if not already populated."""
    if _key("initialized") in state:
        return

    state[_key("product_name")] = ""
    state[_key("category")] = ProductCategory.SKINCARE
    state[_key("purchase_frequency")] = PurchaseFrequency.CONSUMABLE
    state[_key("value_driver")] = ValueDriver.FUNCTIONAL_UTILITY
    state[_key("units_per_pack_default")] = 1
    state[_key("landed_cogs_per_unit")] = 10.00
    state[_key("fulfillment_shipping_per_order")] = 6.00

    # FR-03: Zero-telemetry checkboxes default ON -> send None
    state[_key("unknown_return_rate")] = True
    state[_key("expected_return_rate_pct")] = 5.0
    state[_key("unknown_cac")] = True
    state[_key("estimated_cac")] = 25.00

    state[_key("future_wholesale_margin_buffer_pct")] = 35.0
    state[_key("planned_promo_discount_buffer_pct")] = 15.0

    state[_key("direct_count")] = _MIN_DIRECT_COMPETITORS
    for idx in range(_MAX_DIRECT_COMPETITORS):
        state[_key(f"direct_name_{idx}")] = ""
        state[_key(f"direct_price_{idx}")] = 0.0

    state[_key("sub_count")] = 0
    for idx in range(_MAX_SUBSTITUTES):
        state[_key(f"sub_name_{idx}")] = ""
        state[_key(f"sub_price_{idx}")] = 0.0

    state[_key("initialized")] = True


def apply_preset_to_state(preset: PricingInput, state: MutableMapping[str, Any]) -> None:
    """Populate form session state from a ``PricingInput`` preset."""
    init_form_state(state)

    state[_key("product_name")] = preset.product_name
    state[_key("category")] = preset.category
    state[_key("purchase_frequency")] = preset.purchase_frequency
    state[_key("value_driver")] = preset.value_driver
    state[_key("units_per_pack_default")] = preset.units_per_pack_default
    state[_key("landed_cogs_per_unit")] = float(preset.landed_cogs_per_unit)
    state[_key("fulfillment_shipping_per_order")] = float(
        preset.fulfillment_shipping_per_order
    )

    if preset.expected_return_rate_pct is None:
        state[_key("unknown_return_rate")] = True
    else:
        state[_key("unknown_return_rate")] = False
        state[_key("expected_return_rate_pct")] = float(preset.expected_return_rate_pct)

    if preset.estimated_cac is None:
        state[_key("unknown_cac")] = True
    else:
        state[_key("unknown_cac")] = False
        state[_key("estimated_cac")] = float(preset.estimated_cac)

    state[_key("future_wholesale_margin_buffer_pct")] = float(
        preset.future_wholesale_margin_buffer_pct
    )
    state[_key("planned_promo_discount_buffer_pct")] = float(
        preset.planned_promo_discount_buffer_pct
    )

    state[_key("direct_count")] = len(preset.direct_competitors)
    for idx in range(_MAX_DIRECT_COMPETITORS):
        if idx < len(preset.direct_competitors):
            comp = preset.direct_competitors[idx]
            state[_key(f"direct_name_{idx}")] = comp.name
            state[_key(f"direct_price_{idx}")] = float(comp.price)
        else:
            state[_key(f"direct_name_{idx}")] = ""
            state[_key(f"direct_price_{idx}")] = 0.0

    state[_key("sub_count")] = len(preset.substitute_alternatives)
    for idx in range(_MAX_SUBSTITUTES):
        if idx < len(preset.substitute_alternatives):
            sub = preset.substitute_alternatives[idx]
            state[_key(f"sub_name_{idx}")] = sub.name
            state[_key(f"sub_price_{idx}")] = float(sub.price)
        else:
            state[_key(f"sub_name_{idx}")] = ""
            state[_key(f"sub_price_{idx}")] = 0.0


def build_pricing_input_from_state(state: Mapping[str, Any]) -> PricingInput:
    """Construct and validate a ``PricingInput`` from form state values."""
    direct_count = int(state.get(_key("direct_count"), _MIN_DIRECT_COMPETITORS))
    direct_competitors: List[Dict[str, Any]] = [
        {
            "name": str(state.get(_key(f"direct_name_{idx}"), "")).strip(),
            "price": float(state.get(_key(f"direct_price_{idx}"), 0.0)),
        }
        for idx in range(direct_count)
    ]

    sub_count = int(state.get(_key("sub_count"), 0))
    substitute_alternatives: List[Dict[str, Any]] = [
        {
            "name": str(state.get(_key(f"sub_name_{idx}"), "")).strip(),
            "price": float(state.get(_key(f"sub_price_{idx}"), 0.0)),
        }
        for idx in range(sub_count)
    ]

    expected_return_rate_pct: Optional[float] = (
        None
        if bool(state.get(_key("unknown_return_rate"), True))
        else float(state.get(_key("expected_return_rate_pct"), 0.0))
    )
    estimated_cac: Optional[float] = (
        None
        if bool(state.get(_key("unknown_cac"), True))
        else float(state.get(_key("estimated_cac"), 0.0))
    )

    return PricingInput(
        product_name=str(state.get(_key("product_name"), "")).strip(),
        category=state[_key("category")],
        purchase_frequency=state[_key("purchase_frequency")],
        value_driver=state[_key("value_driver")],
        units_per_pack_default=int(state.get(_key("units_per_pack_default"), 1)),
        landed_cogs_per_unit=float(state.get(_key("landed_cogs_per_unit"), 0.0)),
        fulfillment_shipping_per_order=float(
            state.get(_key("fulfillment_shipping_per_order"), 0.0)
        ),
        expected_return_rate_pct=expected_return_rate_pct,
        estimated_cac=estimated_cac,
        future_wholesale_margin_buffer_pct=float(
            state.get(_key("future_wholesale_margin_buffer_pct"), 35.0)
        ),
        planned_promo_discount_buffer_pct=float(
            state.get(_key("planned_promo_discount_buffer_pct"), 15.0)
        ),
        direct_competitors=direct_competitors,
        substitute_alternatives=substitute_alternatives,
    )


def format_validation_errors(exc: ValidationError) -> List[str]:
    """Convert a Pydantic ``ValidationError`` into friendly per-field messages."""
    messages: List[str] = []
    for err in exc.errors():
        loc = err.get("loc", ())
        msg = str(err.get("msg", "Invalid value."))
        if not loc:
            messages.append(msg)
            continue

        root = str(loc[0])
        label = _FIELD_LABELS.get(root, root.replace("_", " ").title())

        if root in ("direct_competitors", "substitute_alternatives") and len(loc) >= 2:
            row_idx = loc[1]
            row_label = (
                f"Direct Competitor #{int(row_idx) + 1}"
                if root == "direct_competitors"
                else f"Substitute #{int(row_idx) + 1}"
            )
            sub_field = str(loc[2]).title() if len(loc) >= 3 else ""
            prefix = f"{row_label} ({sub_field})" if sub_field else row_label
            messages.append(f"{prefix}: {msg}")
        else:
            messages.append(f"{label}: {msg}")
    return messages


def render_input_form() -> Optional[PricingInput]:
    """Render the left-sidebar pricing input form.

    Returns:
        A validated ``PricingInput`` when the user submits valid values,
        otherwise ``None``.
    """
    init_form_state(st.session_state)

    with st.sidebar:
        st.header("Product & Market Inputs")

        # --- Quick-Load Presets ---
        st.subheader("Quick-Load Archetype Presets")
        for preset_name, preset_data in PRESETS.items():
            if st.button(
                preset_name,
                key=_key(f"preset_btn_{preset_name}"),
                use_container_width=True,
            ):
                apply_preset_to_state(preset_data, st.session_state)
                st.rerun()

        st.divider()

        # --- 1. Product Profile ---
        st.subheader("1. Product Profile")
        st.text_input(
            "Product Name",
            key=_key("product_name"),
            placeholder="e.g., Nile Roast Cold Brew",
        )
        st.selectbox(
            "Product Category",
            options=list(ProductCategory),
            format_func=lambda cat: _CATEGORY_LABELS[cat],
            key=_key("category"),
        )
        st.selectbox(
            "Purchase Frequency",
            options=list(PurchaseFrequency),
            format_func=lambda freq: _FREQUENCY_LABELS[freq],
            key=_key("purchase_frequency"),
        )
        st.selectbox(
            "Primary Value Driver",
            options=list(ValueDriver),
            format_func=lambda drv: _VALUE_DRIVER_LABELS[drv],
            key=_key("value_driver"),
        )
        st.number_input(
            "Default Units per Pack",
            min_value=1,
            step=1,
            key=_key("units_per_pack_default"),
        )

        st.divider()

        # --- 2. Cost Structure & Buffers ---
        st.subheader("2. Cost Structure & Buffers")
        st.number_input(
            "Landed COGS per Unit ($)",
            min_value=0.0,
            step=0.50,
            format="%.2f",
            key=_key("landed_cogs_per_unit"),
        )
        st.number_input(
            "Fulfillment & Shipping per Order ($)",
            min_value=0.0,
            step=0.50,
            format="%.2f",
            key=_key("fulfillment_shipping_per_order"),
        )

        # FR-03 Optional Return Rate
        unknown_return = st.checkbox(
            "Return rate: I don't know yet",
            key=_key("unknown_return_rate"),
        )
        if unknown_return:
            st.caption("A category benchmark return rate will be applied automatically.")
        else:
            st.number_input(
                "Expected Return Rate (%)",
                min_value=0.0,
                max_value=90.0,
                step=0.5,
                format="%.1f",
                key=_key("expected_return_rate_pct"),
            )

        # FR-03 Optional Paid CAC
        unknown_cac = st.checkbox(
            "Paid acquisition CAC: I don't know yet",
            key=_key("unknown_cac"),
        )
        if unknown_cac:
            st.caption("A category benchmark acquisition cost (CAC) will be applied automatically.")
        else:
            st.number_input(
                "Estimated Paid CAC ($)",
                min_value=0.0,
                step=1.00,
                format="%.2f",
                key=_key("estimated_cac"),
            )

        st.number_input(
            "Future Wholesale Margin Buffer (%)",
            min_value=0.0,
            max_value=70.0,
            step=1.0,
            format="%.1f",
            key=_key("future_wholesale_margin_buffer_pct"),
        )
        st.number_input(
            "Planned Promo Discount Buffer (%)",
            min_value=0.0,
            max_value=50.0,
            step=1.0,
            format="%.1f",
            key=_key("planned_promo_discount_buffer_pct"),
        )

        st.divider()

        # --- 3. Direct Category Competitors (3-5) ---
        st.subheader("3. Direct Competitors (3–5)")
        st.caption(
            "Enter current prices for comparable products. Use one currency and a consistent "
            "pack size and shipping basis."
        )
        direct_count = int(st.session_state[_key("direct_count")])
        for idx in range(direct_count):
            col_name, col_price = st.columns([2, 1])
            with col_name:
                st.text_input(
                    f"Competitor {idx + 1} Name",
                    key=_key(f"direct_name_{idx}"),
                    placeholder="Brand / SKU",
                )
            with col_price:
                st.number_input(
                    f"Price {idx + 1} ($)",
                    min_value=0.0,
                    step=1.00,
                    format="%.2f",
                    key=_key(f"direct_price_{idx}"),
                )

        col_add_d, col_rem_d = st.columns(2)
        with col_add_d:
            if st.button(
                "+ Add Direct",
                key=_key("add_direct_btn"),
                disabled=direct_count >= _MAX_DIRECT_COMPETITORS,
                use_container_width=True,
            ):
                st.session_state[_key("direct_count")] = direct_count + 1
                st.rerun()
        with col_rem_d:
            if st.button(
                "- Remove Direct",
                key=_key("rem_direct_btn"),
                disabled=direct_count <= _MIN_DIRECT_COMPETITORS,
                use_container_width=True,
            ):
                st.session_state[_key("direct_count")] = direct_count - 1
                st.rerun()

        st.divider()

        # --- 4. Substitute Alternatives (0-5, separate section) ---
        st.subheader("4. Substitute Alternatives (Optional, 0–5)")
        st.caption("Non-category alternatives (tracked separately from direct peers).")
        sub_count = int(st.session_state[_key("sub_count")])
        for idx in range(sub_count):
            col_name, col_price = st.columns([2, 1])
            with col_name:
                st.text_input(
                    f"Substitute {idx + 1} Name",
                    key=_key(f"sub_name_{idx}"),
                    placeholder="Alternative product",
                )
            with col_price:
                st.number_input(
                    f"Sub Price {idx + 1} ($)",
                    min_value=0.0,
                    step=1.00,
                    format="%.2f",
                    key=_key(f"sub_price_{idx}"),
                )

        col_add_s, col_rem_s = st.columns(2)
        with col_add_s:
            if st.button(
                "+ Add Substitute",
                key=_key("add_sub_btn"),
                disabled=sub_count >= _MAX_SUBSTITUTES,
                use_container_width=True,
            ):
                st.session_state[_key("sub_count")] = sub_count + 1
                st.rerun()
        with col_rem_s:
            if st.button(
                "- Remove Substitute",
                key=_key("rem_sub_btn"),
                disabled=sub_count <= 0,
                use_container_width=True,
            ):
                st.session_state[_key("sub_count")] = sub_count - 1
                st.rerun()

        st.divider()

        submitted = st.button(
            "Analyze Pricing",
            type="primary",
            key=_key("submit_btn"),
            use_container_width=True,
        )

        if not submitted:
            return None

        try:
            return build_pricing_input_from_state(st.session_state)
        except ValidationError as exc:
            st.error("Please fix the following input issues before submitting:")
            for friendly_msg in format_validation_errors(exc):
                st.error(f"• {friendly_msg}")
            return None


def _preview_app() -> None:  # pragma: no cover
    """Standalone preview entrypoint for running this form directly in Streamlit."""
    st.set_page_config(page_title="Pricing Input Form Preview", layout="wide")
    st.title("B2C Pricing Input Form Preview")
    st.caption("Fill in the sidebar inputs or load an archetype preset, then submit.")
    pricing_input = render_input_form()
    if pricing_input is not None:
        st.success(f"Input validated for '{pricing_input.product_name}'.")


if __name__ == "__main__":  # pragma: no cover
    _preview_app()
