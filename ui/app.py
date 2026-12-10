"""Streamlit entry point for the pricing analysis pipeline."""

import sys
from pathlib import Path

import streamlit as st

# Streamlit adds the script's directory to sys.path. Shared modules live one level up.
_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from orchestrator import PricingInferenceError, run_pricing_pipeline  # noqa: E402
from ui.decisions_cards import render_decisions_cards  # noqa: E402
from ui.input_form import render_input_form  # noqa: E402
from ui.report_view import render_report_view  # noqa: E402


def main() -> None:
    st.set_page_config(
        page_title="DTC Pricing Intelligence Engine",
        page_icon="📊",
        layout="wide",
    )
    st.title("AI Pricing Intelligence for Early-Stage DTC Brands")
    st.caption("Unit-economics protected pricing, bundle architecture, and 3-scenario stress testing.")

    pricing_input = render_input_form()
    if pricing_input is not None:
        with st.spinner("Running unit economics, market positioning, and stress-test adjudication..."):
            try:
                st.session_state["deliverable"] = run_pricing_pipeline(pricing_input)
            except PricingInferenceError:
                st.session_state.pop("deliverable", None)
                st.error("Pricing analysis could not be completed. Try again in a moment.")
                return

    deliverable = st.session_state.get("deliverable")
    if deliverable is None:
        st.info("Load a sample preset or enter your product costs, then select Analyze Pricing.")
        return

    render_decisions_cards(deliverable)
    render_report_view(deliverable)


if __name__ == "__main__":
    main()
