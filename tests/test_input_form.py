"""Import and smoke tests for ui/input_form.py."""

from pathlib import Path
from typing import Any, Dict

import pytest
from pydantic import ValidationError
from streamlit.testing.v1 import AppTest

from benchmarks import PRESETS
from schemas import PricingInput
import ui.input_form as input_form


def test_input_form_importable_without_streamlit_server() -> None:
    assert callable(input_form.render_input_form)
    assert callable(input_form.apply_preset_to_state)
    assert callable(input_form.build_pricing_input_from_state)
    assert callable(input_form.format_validation_errors)


def test_nfr01_no_internal_flags_or_engine_imports_in_input_form() -> None:
    source = Path("ui/input_form.py").read_text(encoding="utf-8")
    forbidden_tokens = (
        "single_unit_trap",
        "minimum_viable_cart_aov",
        "survival_floor_price",
        "engines.",
        "from engines",
        "import engines",
    )
    for token in forbidden_tokens:
        assert token not in source, f"NFR-01 violation: found {token!r} in ui/input_form.py"


def test_default_state_enables_fr03_zero_telemetry_checkboxes() -> None:
    state: Dict[str, Any] = {}
    input_form.init_form_state(state)

    assert state[input_form._key("unknown_return_rate")] is True
    assert state[input_form._key("unknown_cac")] is True
    assert state[input_form._key("units_per_pack_default")] == 1
    assert state[input_form._key("direct_count")] == 3
    assert state[input_form._key("sub_count")] == 0


@pytest.mark.parametrize("preset_name", list(PRESETS.keys()))
def test_preset_round_trip_through_form_state(preset_name: str) -> None:
    preset = PRESETS[preset_name]
    state: Dict[str, Any] = {}
    input_form.apply_preset_to_state(preset, state)

    built = input_form.build_pricing_input_from_state(state)
    assert isinstance(built, PricingInput)
    assert built == preset


def test_format_validation_errors_produces_friendly_messages() -> None:
    state: Dict[str, Any] = {}
    input_form.init_form_state(state)
    # Leave product_name blank and competitor prices at 0.0 -> invalid
    with pytest.raises(ValidationError) as exc_info:
        input_form.build_pricing_input_from_state(state)

    messages = input_form.format_validation_errors(exc_info.value)
    assert len(messages) >= 2
    joined = " ".join(messages)
    assert "Product Name" in joined
    assert "Direct Competitor #1" in joined
    assert "Traceback" not in joined


def test_streamlit_apptest_smoke_render_and_preset_submit() -> None:
    app_path = Path(__file__).resolve().parent.parent / "ui" / "input_form.py"
    at = AppTest.from_file(app_path)
    at.run(timeout=15)
    assert not at.exception

    # Default submission with blank fields shows friendly sidebar error, never exception
    at.sidebar.button(key=input_form._key("submit_btn")).click().run(timeout=15)
    assert not at.exception
    assert len(at.sidebar.error) >= 1

    # Load Nile Roast preset and submit -> validates cleanly with success banner
    preset_btn_key = input_form._key("preset_btn_Specialty Coffee (Nile Roast Cold Brew)")
    at.sidebar.button(key=preset_btn_key).click().run(timeout=15)
    assert not at.exception

    at.sidebar.button(key=input_form._key("submit_btn")).click().run(timeout=15)
    assert not at.exception
    assert len(at.success) == 1
    assert "Nile Roast Cold Brew" in at.success[0].value
