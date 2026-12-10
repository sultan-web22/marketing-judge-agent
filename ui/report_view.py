import streamlit as st
from schemas import FinalDeliverable


def render_report_view(deliverable: FinalDeliverable) -> None:
    """Render launch detail and any benchmark disclosures below the decision cards."""
    if deliverable.is_viable:
        st.divider()
        _render_launch_report(deliverable)

    if deliverable.assumed_benchmarks_disclosure:
        with st.expander("Assumed Industry Benchmarks (Zero-Telemetry Defaults)", expanded=False):
            for note in deliverable.assumed_benchmarks_disclosure:
                st.text(f"• {note}")


def _render_launch_report(deliverable: FinalDeliverable) -> None:
    if deliverable.single_unit_warning_callout:
        st.warning("Bundle-First Merchandising Alert")
        st.text(deliverable.single_unit_warning_callout)

    # Executive Summary
    st.subheader("Executive Pricing Strategy")
    st.text(deliverable.executive_summary)

    # Two-Column Strategic Breakdown: Unit Economics Health + Competitor Positioning
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Unit Economics & Margin Health")
        st.text(deliverable.unit_economics_health_summary)

    with col2:
        st.subheader("Competitive & Category Positioning")
        st.text(deliverable.competitor_positioning_summary)

    # 3-Scenario Sensitivity Stress-Test Matrix
    if deliverable.stress_test_matrix:
        st.subheader("3-Scenario Sensitivity Stress-Test")
        matrix_rows = [
            {
                "Scenario": row.scenario_label,
                "Net Profit / Order": row.net_profit_formatted,
                "Net Margin": row.net_margin_formatted,
                "Status": f"✅ {row.status_badge}" if row.status_badge == "PASS" else f"❌ {row.status_badge}",
            }
            for row in deliverable.stress_test_matrix
        ]
        st.table(matrix_rows)

    # Psychological & Merchandising Checklist
    if deliverable.merchandising_checklist:
        st.subheader("Launch Merchandising & Conversion Checklist")
        for item in deliverable.merchandising_checklist:
            st.text(f"☐ {item}")
