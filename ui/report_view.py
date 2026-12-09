import streamlit as st
from schemas import FinalDeliverable


def render_report_view(deliverable: FinalDeliverable) -> None:
    """Renders the Detailed Supporting Report underneath the 3 Final Decisions (FR-14)."""
    st.divider()

    # Single-Unit Trap Warning Callout (only shown if applicable)
    if deliverable.single_unit_warning_callout:
        st.warning(f"**Bundle-First Merchandising Alert:** {deliverable.single_unit_warning_callout}")

    # Executive Summary
    st.subheader("Executive Pricing Strategy")
    st.write(deliverable.executive_summary)

    # Two-Column Strategic Breakdown: Unit Economics Health + Competitor Positioning
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("#### Unit Economics & Margin Health")
        st.info(deliverable.unit_economics_health_summary)

    with col2:
        st.markdown("#### Competitive & Category Positioning")
        st.info(deliverable.competitor_positioning_summary)

    # 3-Scenario Sensitivity Stress-Test Matrix
    st.markdown("#### 3-Scenario Sensitivity Stress-Test")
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
    st.markdown("#### Launch Merchandising & Conversion Checklist")
    for item in deliverable.merchandising_checklist:
        st.markdown(f"- [ ] {item}")

    # Zero-Telemetry Assumed Benchmarks Disclosure (FR-03)
    if deliverable.assumed_benchmarks_disclosure:
        with st.expander("Assumed Industry Benchmarks (Zero-Telemetry Defaults)", expanded=False):
            for note in deliverable.assumed_benchmarks_disclosure:
                st.caption(f"• {note}")
