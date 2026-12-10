"""Offline regression checks for the local evaluation harness."""

import json
import sys

from evals import run
from schemas import OfferArchitectOutput


def test_evaluation_records_stress_arithmetic_error(monkeypatch):
    case = json.loads(run.CASES_PATH.read_text(encoding="utf-8"))[0]
    first, second = case["revision_seed"]
    batch = OfferArchitectOutput.model_validate(
        {"candidates": [{**first, "bundle_price": 1e30}, second]}
    )
    monkeypatch.setattr(run, "run_market_analyst", lambda *_: run._reference_market(case["expected"]))
    monkeypatch.setattr("agents.offer_architect.call_structured_llm", lambda *_: batch)

    result = run.evaluate_case(case, "stages", [])

    assert result["stages"]["offers"]["status"] == "completed"
    assert result["stages"]["stress"]["status"] == "error"
    assert result["stages"]["stress"]["errors"] == [{"type": "InvalidOperation"}]
    assert "judge" not in result["stages"]


def test_evaluation_cli_keeps_all_case_results_on_failed_check(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["evals.run", "--model", "fixture:small"])
    monkeypatch.setattr(run, "installed_model", lambda *_: {"name": "fixture:small"})
    evaluated = []

    def evaluate(case, mode, requests):
        evaluated.append(case["id"])
        return {
            "case": case["id"],
            "stages": {"market": {"status": "completed"}},
            "checks": {"tier_in_fixture_review_range": len(evaluated) > 1},
        }

    monkeypatch.setattr(run, "evaluate_case", evaluate)

    assert run.main() == 1
    results = json.loads(capsys.readouterr().out)["cases"]
    assert len(results) == 3
    assert [result["case"] for result in results] == evaluated
    assert results[0]["checks"]["tier_in_fixture_review_range"] is False


def test_pipeline_wraps_extreme_model_price_arithmetic_error(monkeypatch):
    import pytest

    import orchestrator
    from schemas import PricingInput

    case = json.loads(run.CASES_PATH.read_text(encoding="utf-8"))[0]
    first, second = case["revision_seed"]
    batch = OfferArchitectOutput.model_validate(
        {"candidates": [{**first, "bundle_price": 1e30}, second]}
    )
    monkeypatch.setattr(
        orchestrator, "run_market_analyst", lambda *_: run._reference_market(case["expected"])
    )
    monkeypatch.setattr("agents.offer_architect.call_structured_llm", lambda *_: batch)
    with pytest.raises(orchestrator.PricingInferenceError, match="Offer economics"):
        orchestrator.run_pricing_pipeline(PricingInput.model_validate(case["input"]))
