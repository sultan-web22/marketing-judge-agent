"""Structured offer proposal adapter with deterministic boundary validation."""

from __future__ import annotations

import json
import math
from decimal import Decimal, InvalidOperation
from pathlib import Path

from pydantic import BaseModel

from agents.llm_client import call_structured_llm
from checkout_policy import BNPL_CART_MINIMUM, qualifies_for_installments
from schemas import (
    CandidateOffer,
    MarketAnalysisOutput,
    OfferArchitectOutput,
    PriceEndingStyle,
    PricingInput,
    UnitEconomicsResult,
)

_PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "offer_architect.md"
_BNPL_POLICY = (
    "Set enable_bnpl to true when the primary cart reaches the cutoff, "
    f"including exactly ${BNPL_CART_MINIMUM:,.2f}. Below that, set it to false."
)


def _is_cent_price(value: float) -> bool:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return False
    if not amount.is_finite():
        return False
    return amount * 100 == (amount * 100).to_integral_value()


def _ending_matches(candidate: CandidateOffer) -> bool:
    amount = Decimal(str(candidate.hero_unit_price))
    cents = int((amount * 100).to_integral_value()) % 100
    ending = candidate.ending_style
    return {
        PriceEndingStyle.CHARM_99: cents == 99,
        PriceEndingStyle.CHARM_95: cents == 95,
        PriceEndingStyle.WHOLE_PRESTIGE: cents == 0,
    }[ending]


def _grounded_value_framing(candidate: CandidateOffer) -> str:
    """Render the model's chosen framing with the actual prices and quantities."""
    hero = Decimal(str(candidate.hero_unit_price))
    total = Decimal(str(candidate.bundle_price))
    units = candidate.bundle_units
    strategy = candidate.per_use_framing.strip().casefold()
    if strategy == "bundle_savings":
        savings = hero * units - total
        if savings > 0:
            return (
                f"The {units}-unit bundle costs ${total:,.2f}. "
                f"That’s ${savings:,.2f} below the total at the single-unit reference price."
            )
    if strategy in {"bundle_unit_price", "bundle_savings"}:
        return (
            f"The {units}-unit bundle averages ${total / units:,.2f} per unit "
            f"at ${total:,.2f} total."
        )
    return (
        f"Compare the ${hero:,.2f} single-unit reference with the "
        f"{units}-unit bundle at ${total:,.2f}."
    )


def _reconcile_bundle_quantity(candidate: CandidateOffer, econ: UnitEconomicsResult) -> str:
    """Keep rating alternatives against the engine recommendation during stress testing."""
    rationale = candidate.merchandising_rationale
    recommended = econ.recommended_min_bundle_units
    if not econ.single_unit_trap or candidate.bundle_units == recommended:
        return rationale

    if candidate.bundle_units < recommended:
        advantage_to_test = "Check whether the smaller cart can contribute enough at its proposed price."
    else:
        advantage_to_test = "Test whether customers accept the larger upfront purchase."
    return (
        f"{rationale.rstrip()} The proposed {candidate.bundle_units}-unit cart differs from "
        f"the engine's {recommended}-unit recommendation. {advantage_to_test}"
    ).strip()


def _validate_response(response: object, econ: UnitEconomicsResult) -> OfferArchitectOutput:
    """Re-parse even model instances, then check invariants absent from the root schema."""
    if isinstance(response, BaseModel):
        response = response.model_dump(mode="python")
    elif isinstance(response, dict) and isinstance(response.get("candidates"), list):
        response = {
            **response,
            "candidates": [
                candidate.model_dump(mode="python")
                if isinstance(candidate, BaseModel)
                else candidate
                for candidate in response["candidates"]
            ],
        }
    output = OfferArchitectOutput.model_validate(response)

    seen_ids: set[str] = set()
    normalized_candidates: list[CandidateOffer] = []
    for candidate in output.candidates:
        normalized_id = candidate.offer_id.strip().casefold()
        if not normalized_id:
            raise ValueError("offer_id must not be blank")
        if normalized_id in seen_ids:
            raise ValueError("offer_id must be unique within the batch")
        seen_ids.add(normalized_id)

        for field_name in ("hero_unit_price", "bundle_price", "free_shipping_threshold"):
            amount = getattr(candidate, field_name)
            if not math.isfinite(amount):
                raise ValueError(f"{field_name} must be finite")
            if not _is_cent_price(amount):
                raise ValueError(f"{field_name} must use cent precision")
        if not _ending_matches(candidate):
            raise ValueError("hero_unit_price ending does not match ending_style")

        normalized_candidates.append(
            candidate.model_copy(
                update={
                    "enable_bnpl": qualifies_for_installments(candidate.bundle_price),
                    "per_use_framing": _grounded_value_framing(candidate),
                    "merchandising_rationale": _reconcile_bundle_quantity(candidate, econ),
                }
            )
        )

    # Lock the presentation fields to known pricing and quantity.
    output = OfferArchitectOutput.model_validate(
        {"candidates": [candidate.model_dump(mode="python") for candidate in normalized_candidates]}
    )

    eligible, _rejected = output.partition_candidates(econ)
    signatures: set[tuple[float, int, float, float]] = set()
    for candidate in eligible:
        signature = (
            candidate.hero_unit_price,
            candidate.bundle_units,
            candidate.bundle_price,
            candidate.free_shipping_threshold,
        )
        if signature in signatures:
            raise ValueError(
                "economics-eligible candidates must have distinct pricing, quantity, and shipping treatments"
            )
        signatures.add(signature)

        if candidate.free_shipping_threshold > candidate.bundle_price:
            raise ValueError(
                "free_shipping_threshold must be reachable by bundle_price for economics-eligible candidates"
            )
        if econ.single_unit_trap and candidate.free_shipping_threshold <= candidate.hero_unit_price:
            raise ValueError("free_shipping_threshold must exceed hero_unit_price for trapped candidates")

    return output


def run_offer_architect(
    raw_input: PricingInput,
    unit_economics: UnitEconomicsResult,
    market_analysis: MarketAnalysisOutput,
    revision_feedback: str | None = None,
) -> OfferArchitectOutput:
    """Ask the structured model for a batch and validate it against current inputs."""
    system_prompt = _PROMPT_PATH.read_text(encoding="utf-8")
    user_payload = json.dumps(
        {
            "raw_input": raw_input.model_dump(mode="json"),
            "unit_economics": unit_economics.model_dump(mode="json"),
            "market_analysis": market_analysis.model_dump(mode="json"),
            "revision_feedback": revision_feedback,
            "bnpl_policy": _BNPL_POLICY,
        },
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )
    response = call_structured_llm(system_prompt, user_payload, OfferArchitectOutput)
    return _validate_response(response, unit_economics)
