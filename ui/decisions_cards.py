"""Founder-facing launch decision cards."""

import streamlit as st

from schemas import FinalDeliverable


def render_decisions_cards(deliverable: FinalDeliverable) -> None:
    """Render the approved launch decisions or the no-viable-offer recovery path."""
    if not deliverable.is_viable:
        recovery = deliverable.no_viable_offer
        # FinalDeliverable validates this branch, but keep the access guarded for safety.
        if recovery is None:
            return

        with st.container(border=True):
            st.caption("OFFER RECOVERY")
            st.text(recovery.headline_message)
            st.text(f"Minimum adjustment required: {recovery.minimal_adjustment_required}")

            reductions = []
            if recovery.required_cogs_reduction_pct is not None:
                reductions.append(f"COGS reduction: {recovery.required_cogs_reduction_pct:g}%")
            if recovery.required_cac_reduction_pct is not None:
                reductions.append(f"CAC reduction: {recovery.required_cac_reduction_pct:g}%")
            if reductions:
                st.text(f"Required reductions: {' · '.join(reductions)}")

            st.text("Next steps")
            for step in recovery.actionable_next_steps:
                st.text(f"• {step}")
        return

    # Do not touch decision fields until after the viability branch above.
    hero = deliverable.decision_1_hero
    bundle = deliverable.decision_2_bundle
    rulebook = deliverable.decision_3_rulebook
    if hero is None or bundle is None or rulebook is None:
        return

    hero_card, bundle_card, launch_card = st.columns(3)

    with hero_card:
        with st.container(border=True):
            st.caption("DECISION 1 · HERO PRICE")
            hero_label = "Hero price reference" if bundle.is_mandatory_default else "Hero price"
            st.caption(hero_label)
            st.text(hero.retail_price_formatted)
            st.text(f"Price ending: {hero.price_ending_strategy.value}")
            st.text(f"Value framing: {hero.per_use_value_framing}")

    with bundle_card:
        with st.container(border=True):
            if bundle.is_mandatory_default:
                st.caption("DECISION 2 · PRIMARY BUNDLE")
                st.info("Mandatory default")
            else:
                st.caption("DECISION 2 · BUNDLE UPSELL")

            st.text(bundle.bundle_title)
            st.caption("Bundle price")
            st.text(bundle.bundle_price_formatted)
            st.text(f"Units in bundle: {bundle.bundle_units}")
            if bundle.is_mandatory_default:
                st.text(f"Primary checkout action: Choose {bundle.bundle_title}")
            st.text(f"Free shipping threshold: {bundle.free_shipping_threshold_formatted}")
            st.text(f"Installment guidance: {bundle.bnpl_recommendation}")

    with launch_card:
        with st.container(border=True):
            st.caption("DECISION 3 · LAUNCH & PROMO RULEBOOK")
            st.text(f"Launch tactic: {rulebook.launch_pricing_tactic.value}")
            st.caption("Hard maximum discount")
            st.text(rulebook.hard_max_discount_ceiling)
            st.text(f"Guardrail: {rulebook.guardrail_warning}")
