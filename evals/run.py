"""Run one local, serial Ollama evaluation through the production pricing interfaces."""

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from typing import Any
from unittest.mock import patch
from urllib.parse import urlsplit

import httpx
from openai import OpenAI
from pydantic import BaseModel, ValidationError

from agents.market_analyst import run_market_analyst
from agents.offer_architect import run_offer_architect
from agents.pricing_judge import run_pricing_judge
from agents.report_writer import run_report_writer
from engines.stress_test import run_stress_test
from engines.unit_economics import compute_unit_economics
from orchestrator import run_pricing_pipeline
from schemas import (
    CandidateOffer,
    DeterministicCompetitorStats,
    FinalDeliverable,
    JudgeDecision,
    LaunchTactic,
    MarketAnalysisOutput,
    OfferArchitectOutput,
    OfferStressTestReport,
    PricingInput,
    UnitEconomicsResult,
)

CASES_PATH = Path(__file__).with_name("cases.json")
MARKET_STATS = (
    "direct_competitor_price_min",
    "direct_competitor_price_median",
    "direct_competitor_price_max",
)


def local_origin(base_url: str) -> str:
    parsed = urlsplit(base_url)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in ("127.0.0.1", "::1", "localhost")
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path.rstrip("/") != "/v1"
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Use an HTTP Ollama loopback URL ending in /v1.")
    return f"{parsed.scheme}://{parsed.netloc}"


def installed_model(client: httpx.Client, origin: str, model: str) -> dict[str, Any]:
    """Verify model identity and size without loading it."""
    response = client.get(f"{origin}/api/tags", timeout=5)
    response.raise_for_status()
    matches = [entry for entry in response.json()["models"] if entry.get("name") == model]
    if len(matches) != 1:
        raise ValueError("Select an exact model name from the local Ollama model list.")
    entry = matches[0]
    details = entry.get("details") or {}
    parameter_size = str(details.get("parameter_size") or "")
    size = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([BM])", parameter_size, re.IGNORECASE)
    if size is None:
        raise ValueError("Ollama did not report a recognizable model parameter count.")
    billions = Decimal(size[1]) / (1000 if size[2].upper() == "M" else 1)
    model_label = model.casefold()
    if (
        billions >= 9
        or re.search(r"(?:^|[:_/-])9b(?:$|[:_/-])", model_label)
        or "cloud" in model_label
        or entry.get("remote_model")
    ):
        raise ValueError("Use a locally installed model smaller than 9B parameters.")
    return {
        "name": model,
        "digest": entry.get("digest"),
        "parameter_size": parameter_size,
        "quantization": details.get("quantization_level"),
    }


def _error_details(error: Exception) -> list[dict[str, Any]]:
    causes = []
    while error is not None and len(causes) < 3:
        info = {"type": type(error).__name__}
        if isinstance(error, ValidationError):
            info["fields"] = [
                {"path": item["loc"], "type": item["type"]}
                for item in error.errors(include_url=False, include_context=False, include_input=False)
            ]
        elif getattr(error, "status_code", None):
            info["http_status"] = error.status_code
        elif type(error) is ValueError and str(error).startswith(
            ("hero_unit_price", "free_shipping_threshold", "offer_id", "LLM ", "economics-eligible")
        ):
            info["reason"] = str(error)
        causes.append(info)
        error = error.__cause__
    return causes


@dataclass
class Probe:
    case_id: str
    expected: dict[str, Any]
    requests: list[str]
    stages: dict[str, Any] = field(default_factory=dict)
    checks: dict[str, bool] = field(default_factory=dict)

    def record[T](self, name: str, fn: Callable[..., T], *args: Any) -> T | None:
        start, count = perf_counter(), len(self.requests)
        print(f"{self.case_id} · {name}", file=sys.stderr, flush=True)
        stage: dict[str, Any] = {}
        try:
            result = fn(*args)
            if isinstance(result, BaseModel):
                stage["output"] = result.model_dump(mode="json")
        except Exception as error:
            stage["status"] = "error"
            stage["errors"] = _error_details(error)
            result = None
        else:
            stage["status"] = "completed"
        stage["seconds"] = round(perf_counter() - start, 3)
        stage["model_requests"] = len(self.requests) - count
        self.stages.setdefault(name, {}).update(stage)
        return result

    def result(self) -> dict[str, Any]:
        return {
            "case": self.case_id,
            "rubric": self.expected,
            "stages": self.stages,
            "checks": self.checks,
        }


def _stress_eligible(
    probe: Probe, batch: OfferArchitectOutput, raw: PricingInput, econ: UnitEconomicsResult
) -> list[OfferStressTestReport]:
    eligible, rejected = batch.partition_candidates(econ)
    reports = [run_stress_test(offer, raw, econ) for offer in eligible]
    probe.stages["stress"] = {
        "passed": [report.offer_id for report in reports if report.overall_passed],
        "rejected_before_stress": {offer.offer_id: reasons for offer, reasons in rejected},
        "reports": [report.model_dump(mode="json") for report in reports],
    }
    return reports


def _check_report(probe: Probe, report: FinalDeliverable, offer: CandidateOffer) -> None:
    hero = report.decision_1_hero
    bundle = report.decision_2_bundle
    probe.checks["report_approved_price_and_quantity"] = bool(
        report.is_viable and hero and bundle
        and hero.retail_price_formatted == f"${offer.hero_unit_price:,.2f}"
        and bundle.bundle_price_formatted == f"${offer.bundle_price:,.2f}"
        and bundle.bundle_units == offer.bundle_units
    )
    probe.checks["report_has_three_passing_rows"] = (
        len(report.stress_test_matrix) == 3
        and all(row.status_badge == "PASS" for row in report.stress_test_matrix)
    )


def _run_stages(probe: Probe, raw: PricingInput, econ: UnitEconomicsResult) -> None:
    market = probe.record("market", run_market_analyst, raw, econ)
    if market is None:
        return
    stats = market.competitor_stats.model_dump()
    probe.checks["competitor_stats_match_fixture"] = (
        [stats[key] for key in MARKET_STATS] == probe.expected["direct_stats"]
    )
    probe.checks["tier_in_fixture_review_range"] = (
        market.recommended_tier.value in probe.expected["acceptable_tiers"]
    )
    if not probe.expected["headroom"]:
        probe.checks["no_headroom_distinct_from_middle_dead_zone"] = not market.in_middle_dead_zone
    batch = probe.record("offers", run_offer_architect, raw, econ, market)
    if batch is None:
        return
    reports = probe.record("stress", _stress_eligible, probe, batch, raw, econ)
    if reports is None:
        return
    probe.checks["at_least_one_offer_passes_stress"] = any(report.overall_passed for report in reports)
    decision = probe.record("judge", run_pricing_judge, econ, market, batch, reports)
    probe.checks["judge_approves_passing_offer"] = bool(decision and decision.approved)
    if decision is None or not decision.approved:
        return
    selected = next((offer for offer in batch.candidates if offer.offer_id == decision.selected_offer_id), None)
    selected_stress = next(
        (report for report in reports if report.offer_id == decision.selected_offer_id), None
    )
    probe.checks["judge_selects_passing_offer"] = bool(
        selected and selected_stress and selected_stress.overall_passed
    )
    if selected is None or selected_stress is None or not selected_stress.overall_passed:
        return
    rejected_ids = [offer.offer_id for offer in batch.candidates if offer.offer_id != selected.offer_id]
    report = probe.record(
        "report", run_report_writer, raw, econ, market, selected, selected_stress, decision,
        rejected_ids,
    )
    if report is not None:
        _check_report(probe, report, selected)


def _reference_market(expected: dict[str, Any]) -> MarketAnalysisOutput:
    """A labeled fixture to isolate a downstream model call."""
    return MarketAnalysisOutput(
        recommended_tier=expected["acceptable_tiers"][0],
        competitor_stats=DeterministicCompetitorStats(
            **dict(zip(MARKET_STATS, expected["direct_stats"], strict=True))
        ),
        in_middle_dead_zone=False,
        dead_zone_reasoning=(
            "The reported range includes direct prices above the floor."
            if expected["headroom"]
            else "No observed direct listing is above the standalone floor."
        ),
        strategic_positioning_notes="Use the reported direct prices as a small comparison set.",
    )


def _prepare_revision_fixture(
    probe: Probe, case: dict[str, Any], raw: PricingInput, econ: UnitEconomicsResult
) -> tuple[MarketAnalysisOutput, OfferArchitectOutput, list[OfferStressTestReport]]:
    market = _reference_market(probe.expected)
    batch = OfferArchitectOutput.model_validate({"candidates": case["revision_seed"]})
    reports = [run_stress_test(offer, raw, econ) for offer in batch.candidates]
    probe.stages["revision_fixture"] = {
        "market": market.model_dump(mode="json"),
        "offers": batch.model_dump(mode="json"),
        "reports": [report.model_dump(mode="json") for report in reports],
    }
    probe.checks["seed_proposals_reach_stress_but_fail"] = all(
        not offer.check_economics(econ) and not report.overall_passed
        for offer, report in zip(batch.candidates, reports, strict=True)
    )
    return market, batch, reports


def _run_revision(
    probe: Probe, case: dict[str, Any], raw: PricingInput, econ: UnitEconomicsResult
) -> None:
    fixture = probe.record("revision_fixture", _prepare_revision_fixture, probe, case, raw, econ)
    if fixture is None or not probe.checks["seed_proposals_reach_stress_but_fail"]:
        return
    market, batch, reports = fixture
    verdict = probe.record("judge_feedback", run_pricing_judge, econ, market, batch, reports)
    if verdict is None:
        return
    feedback = verdict.revision_feedback_for_architect
    probe.checks["judge_requests_revision_for_failed_fixtures"] = not verdict.approved and bool(feedback)
    if verdict.approved or not feedback:
        return
    revised = probe.record("revision", run_offer_architect, raw, econ, market, feedback)
    if revised is None:
        return
    revised_reports = probe.record("stress", _stress_eligible, probe, revised, raw, econ)
    if revised_reports is None:
        return
    probe.checks["revision_repairs_a_failed_scenario"] = any(
        report.overall_passed for report in revised_reports
    )


def _prepare_report_fixture(
    probe: Probe, case: dict[str, Any], raw: PricingInput, econ: UnitEconomicsResult
) -> tuple[MarketAnalysisOutput, CandidateOffer, OfferStressTestReport, JudgeDecision]:
    market = _reference_market(probe.expected)
    offer = CandidateOffer.model_validate(case["report_seed"])
    stress = run_stress_test(offer, raw, econ)
    decision = JudgeDecision(
        approved=True,
        selected_offer_id=offer.offer_id,
        launch_tactic_name=LaunchTactic.FULL_PRICE_SKIMMING,
        approved_max_discount_ceiling_pct=0,
        judge_reasoning="Fixture approval for a passing offer at full price.",
    )
    probe.stages["report_fixture"] = {
        "market": market.model_dump(mode="json"),
        "offer": offer.model_dump(mode="json"),
        "stress": stress.model_dump(mode="json"),
        "decision": decision.model_dump(mode="json"),
    }
    probe.checks["seed_offer_eligible_and_passing"] = not offer.check_economics(econ) and stress.overall_passed
    return market, offer, stress, decision


def _run_report(
    probe: Probe, case: dict[str, Any], raw: PricingInput, econ: UnitEconomicsResult
) -> None:
    fixture = probe.record("report_fixture", _prepare_report_fixture, probe, case, raw, econ)
    if fixture is None or not probe.checks["seed_offer_eligible_and_passing"]:
        return
    market, offer, stress, decision = fixture
    report = probe.record("report", run_report_writer, raw, econ, market, offer, stress, decision)
    if report is not None:
        _check_report(probe, report, offer)


def evaluate_case(case: dict[str, Any], mode: str, requests: list[str]) -> dict[str, Any]:
    probe = Probe(case["id"], case["expected"], requests)
    raw = probe.record("input", PricingInput.model_validate, case["input"])
    if raw is None:
        return probe.result()
    if mode == "pipeline":
        deliverable = probe.record("pipeline", run_pricing_pipeline, raw)
        probe.checks["pipeline_returns_approved_offer"] = bool(deliverable and deliverable.is_viable)
        return probe.result()
    econ = probe.record("economics", compute_unit_economics, raw)
    if econ is None:
        return probe.result()
    probe.checks["trap_matches_fixture"] = econ.single_unit_trap == probe.expected["single_unit_trap"]
    probe.checks["observed_headroom_matches_fixture"] = (
        (econ.survival_floor_price < probe.expected["direct_stats"][2]) == probe.expected["headroom"]
    )
    if mode == "stages":
        _run_stages(probe, raw, econ)
    elif mode == "revision":
        _run_revision(probe, case, raw, econ)
    else:
        _run_report(probe, case, raw, econ)
    return probe.result()


def main() -> int:
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=(
            "Exit status 1 indicates a stage error or failed automated check. "
            "Expected rejection states such as the revision seed failures are valid probe results. "
            "Use the rubric for qualitative review."
        ),
    )
    parser.add_argument("--model", required=True, help="Exact installed Ollama model tag.")
    parser.add_argument("--base-url", default="http://127.0.0.1:11434/v1")
    parser.add_argument("--mode", choices=("stages", "pipeline", "revision", "report"), default="stages")
    parser.add_argument("--case", choices=[case["id"] for case in cases])
    parser.add_argument("--timeout", type=float, default=60, help="Seconds per model request.")
    args = parser.parse_args()
    if not 0 < args.timeout <= 300:
        parser.error("Choose a timeout from 1 to 300 seconds.")

    selected = [case for case in cases if args.case is None or case["id"] == args.case]
    if args.mode in ("revision", "report"):
        selected = [case for case in selected if f"{args.mode}_seed" in case]
    if not selected:
        parser.error("The selected case has no fixture for this probe.")

    requests: list[str] = []
    source_files = [
        CASES_PATH,
        *sorted((CASES_PATH.parent.parent / "agents").glob("*.py")),
        *sorted((CASES_PATH.parent.parent / "prompts").glob("*.md")),
        CASES_PATH.parent.parent / "schemas.py",
        CASES_PATH.parent.parent / "orchestrator.py",
        CASES_PATH.parent.parent / "checkout_policy.py",
    ]
    source_hashes = {
        str(path.relative_to(CASES_PATH.parent.parent)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in source_files
    }

    def trace(request: httpx.Request) -> None:
        if request.url.path == "/v1/chat/completions":
            requests.append(request.url.path)

    try:
        origin = local_origin(args.base_url)
        with httpx.Client(
            trust_env=False, follow_redirects=False, timeout=args.timeout,
            event_hooks={"request": [trace]},
        ) as http_client:
            model_info = installed_model(http_client, origin, args.model)
            with OpenAI(
                base_url=f"{origin}/v1", api_key="ollama", http_client=http_client,
                timeout=args.timeout, max_retries=0,
            ) as client:
                # Only client configuration is substituted. All inference and stage code runs live.
                with patch("agents.llm_client.get_llm_client", return_value=(client, args.model)):
                    results = [evaluate_case(case, args.mode, requests) for case in selected]
    except ValueError as error:
        parser.error(str(error))
    except httpx.HTTPError as error:
        parser.error(f"Could not read the installed Ollama model list ({type(error).__name__}).")

    print(json.dumps({
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "source_sha256": source_hashes,
        "mode": args.mode,
        "model": model_info,
        "model_requests": len(requests),
        "cases": results,
    }, allow_nan=False))
    return int(any(
        not all(result["checks"].values())
        or any(stage.get("status") == "error" for stage in result["stages"].values())
        for result in results
    ))


if __name__ == "__main__":
    raise SystemExit(main())
