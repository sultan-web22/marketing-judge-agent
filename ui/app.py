import streamlit as st
from orchestrator import run_pricing_pipeline
from schemas import (
    CompetitorItem,
    FinalDeliverable,
    PricingInput,
    ProductCategory,
    PurchaseFrequency,
    ValueDriver,
)
from ui.report_view import render_report_view

# Optional imports from Member 1 and Member 2 UI components with clean built-in fallbacks
try:
    from ui.input_form import render_input_form
except ImportError:
    render_input_form = None

try:
    from ui.decisions_cards import render_decisions_cards
except ImportError:
    render_decisions_cards = None


PRESETS: dict[str, PricingInput] = {
    "Specialty Cold Brew (Trapped Single-Unit)": PricingInput(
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
    ),
    "Mid-Tier Skincare Serum (Zero Telemetry)": PricingInput(
        product_name="Niacinamide Barrier Repair Serum",
        category=ProductCategory.SKINCARE,
        purchase_frequency=PurchaseFrequency.CONSUMABLE,
        value_driver=ValueDriver.FUNCTIONAL_UTILITY,
        units_per_pack_default=1,
        landed_cogs_per_unit=6.20,
        fulfillment_shipping_per_order=5.00,
        expected_return_rate=None,
        estimated_cac=None,
        future_wholesale_margin_buffer=0.40,
        planned_promo_discount_buffer=0.15,
        competitors=[
            CompetitorItem(name="Glow Recipe Dew Drops", price=35.00, is_direct_competitor=True),
            CompetitorItem(name="Paula's Choice 10% Niacinamide", price=44.00, is_direct_competitor=True),
            CompetitorItem(name="The Ordinary Niacinamide", price=10.80, is_direct_competitor=False),
        ],
    ),
    "High-Ticket Dutch Oven (BNPL Eligible)": PricingInput(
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
    ),
}


def _fallback_input_form(preset: PricingInput) -> PricingInput | None:
    """Built-in sidebar form if Member 1's ui/input_form.py is not yet present."""
    with st.form("pricing_input_form"):
        product_name = st.text_input("Product Name", value=preset.product_name)
        category = st.selectbox(
            "Category",
            options=list(ProductCategory),
            index=list(ProductCategory).index(preset.category),
            format_func=lambda c: c.value.replace("_", " ").title(),
        )
        frequency = st.selectbox(
            "Purchase Frequency",
            options=list(PurchaseFrequency),
            index=list(PurchaseFrequency).index(preset.purchase_frequency),
            format_func=lambda f: f.value.replace("_", " ").title(),
        )
        value_driver = st.selectbox(
            "Primary Value Driver",
            options=list(ValueDriver),
            index=list(ValueDriver).index(preset.value_driver),
            format_func=lambda v: v.value.replace("_", " ").title(),
        )

        st.markdown("**Unit Costs & Buffers**")
        cogs = st.number_input("Landed COGS / Unit ($)", min_value=0.01, value=float(preset.landed_cogs_per_unit), step=0.50)
        shipping = st.number_input("Fulfillment & Shipping / Order ($)", min_value=0.0, value=float(preset.fulfillment_shipping_per_order), step=0.50)

        unknown_telemetry = st.checkbox(
            "No historical telemetry (apply category benchmarks)",
            value=(preset.expected_return_rate is None or preset.estimated_cac is None),
        )
        if unknown_telemetry:
            return_rate = None
            cac = None
        else:
            return_rate = st.slider("Expected Return Rate (%)", 0, 50, int((preset.expected_return_rate or 0.05) * 100)) / 100.0
            cac = st.number_input("Estimated Paid CAC ($)", min_value=0.0, value=float(preset.estimated_cac or 15.0), step=1.0)

        wholesale_buf = st.slider("Future Wholesale Margin Buffer (%)", 0, 60, int(preset.future_wholesale_margin_buffer * 100)) / 100.0
        promo_buf = st.slider("Planned Promo Discount Buffer (%)", 0, 40, int(preset.planned_promo_discount_buffer * 100)) / 100.0

        st.markdown("**Competitor Anchors (3 SKUs)**")
        competitors: list[CompetitorItem] = []
        for idx, comp in enumerate(preset.competitors[:3]):
            c_name = st.text_input(f"Competitor {idx + 1} Name", value=comp.name, key=f"cname_{idx}")
            c_price = st.number_input(f"Competitor {idx + 1} Price ($)", min_value=0.01, value=float(comp.price), step=1.0, key=f"cprice_{idx}")
            competitors.append(CompetitorItem(name=c_name, price=c_price, is_direct_competitor=True))

        submitted = st.form_submit_button("Generate Launch Pricing", type="primary", use_container_width=True)
        if not submitted:
            return None

        return PricingInput(
            product_name=product_name,
            category=category,
            purchase_frequency=frequency,
            value_driver=value_driver,
            units_per_pack_default=1,
            landed_cogs_per_unit=cogs,
            fulfillment_shipping_per_order=shipping,
            expected_return_rate=return_rate,
            estimated_cac=cac,
            future_wholesale_margin_buffer=wholesale_buf,
            planned_promo_discount_buffer=promo_buf,
            competitors=competitors,
        )


def _fallback_decisions_cards(deliverable: FinalDeliverable) -> None:
    """Built-in top cards if Member 2's ui/decisions_cards.py is not yet present (NFR-05)."""
    st.subheader("The 3 Final Launch Decisions")
    c1, c2, c3 = st.columns(3)

    with c1:
        with st.container(border=True):
            st.caption("DECISION 1 · HERO SINGLE-UNIT PRICE")
            st.metric("Retail Price", deliverable.decision_1_hero.retail_price_formatted)
            st.write(f"**Ending:** {deliverable.decision_1_hero.price_ending_strategy}")
            st.write(f"**Framing:** {deliverable.decision_1_hero.per_use_value_framing}")

    with c2:
        with st.container(border=True):
            badge = "MANDATORY DEFAULT" if deliverable.decision_2_bundle.is_mandatory_default else "AOV UPSELL"
            st.caption(f"DECISION 2 · PRIMARY BUNDLE ({badge})")
            st.metric(
                deliverable.decision_2_bundle.bundle_title,
                deliverable.decision_2_bundle.bundle_price_formatted,
            )
            st.write(f"**Free Shipping Bar:** {deliverable.decision_2_bundle.free_shipping_threshold_formatted}")
            st.write(f"**Installments:** {deliverable.decision_2_bundle.bnpl_recommendation}")

    with c3:
        with st.container(border=True):
            st.caption("DECISION 3 · LAUNCH & PROMO RULEBOOK")
            st.metric("Hard Max Discount", deliverable.decision_3_rulebook.hard_max_discount_ceiling)
            st.write(f"**Tactic:** {deliverable.decision_3_rulebook.launch_pricing_tactic}")
            st.write(f"**Guardrail:** {deliverable.decision_3_rulebook.guardrail_warning}")


def main() -> None:
    st.set_page_config(
        page_title="DTC Pricing Intelligence Engine",
        page_icon="📊",
        layout="wide",
    )

    st.title("AI Pricing Intelligence for Early-Stage DTC Brands")
    st.caption("Unit-economics protected pricing, bundle architecture, and 3-scenario stress testing.")

    with st.sidebar:
        st.header("SKU & Cost Inputs")
        selected_preset_name = st.selectbox("Load Sample Brand Archetype", list(PRESETS.keys()))
        active_preset = PRESETS[selected_preset_name]

        if render_input_form is not None:
            pricing_input = render_input_form(active_preset)
        else:
            pricing_input = _fallback_input_form(active_preset)

    if pricing_input is not None:
        with st.spinner("Running unit economics, market positioning, and stress-test adjudication..."):
            st.session_state["deliverable"] = run_pricing_pipeline(pricing_input)

    deliverable: FinalDeliverable | None = st.session_state.get("deliverable")
    if deliverable is None:
        st.info("Select a sample preset or enter your SKU costs in the sidebar, then click **Generate Launch Pricing**.")
        return

    if render_decisions_cards is not None:
        render_decisions_cards(deliverable)
    else:
        _fallback_decisions_cards(deliverable)

    render_report_view(deliverable)


if __name__ == "__main__":
    main()
