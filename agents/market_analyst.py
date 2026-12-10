"""Market analysis backed by deterministic competitor summaries and guarded model output."""

import json
import logging
import math
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from agents.llm_client import call_structured_llm
from schemas import (
    DeterministicCompetitorStats,
    MarketAnalysisOutput,
    PricingInput,
    UnitEconomicsResult,
)

logger = logging.getLogger(__name__)
PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "market_analyst.md"


def _finite(value: float, label: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{label} must be finite")
    return number


def _competitor_stats(raw_input: PricingInput) -> DeterministicCompetitorStats:
    prices = sorted(_finite(item.price, "direct competitor price") for item in raw_input.direct_competitors)
    if not 3 <= len(prices) <= 5:
        raise ValueError("Expected 3 to 5 direct competitor prices")
    middle = len(prices) // 2
    median = (
        prices[middle]
        if len(prices) % 2
        else float(
            (Decimal(str(prices[middle - 1])) + Decimal(str(prices[middle]))) / 2
        )
    )
    return DeterministicCompetitorStats(
        direct_competitor_price_min=prices[0],
        direct_competitor_price_median=median,
        direct_competitor_price_max=prices[-1],
    )


def _money(value: float, label: str) -> float:
    amount = Decimal(str(_finite(value, label)))
    if amount.as_tuple().exponent < -2:
        amount = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return float(amount)


def run_market_analyst(
    raw_input: PricingInput, unit_economics: UnitEconomicsResult
) -> MarketAnalysisOutput:
    """Analyze supplied market offers while keeping statistics and floor checks in Python."""
    stats = _competitor_stats(raw_input)
    floor = _finite(unit_economics.survival_floor_price, "survival floor")
    payload = {
        "raw_input": raw_input.model_dump(mode="json"),
        "unit_economics": unit_economics.model_dump(mode="json"),
        "competitor_stats": stats.model_dump(mode="json"),
    }
    prompt = PROMPT_PATH.read_text(encoding="utf-8")
    response = call_structured_llm(
        prompt, json.dumps(payload, indent=2, allow_nan=False), MarketAnalysisOutput
    )

    # Re-parse even a returned Pydantic instance: model_construct/model_copy can bypass validators.
    data = response.model_dump(mode="python") if isinstance(response, MarketAnalysisOutput) else response
    parsed = MarketAnalysisOutput.model_validate(data)
    if parsed.competitor_stats != stats:
        logger.warning("Market model competitor_stats differed from Python-computed values; using canonical stats")

    band_data = parsed.van_westendorp.model_dump()
    rounded = {
        key: _money(value, f"{key} band") for key, value in band_data.items()
    }
    values = list(rounded.values())
    if any(value <= 0 for value in values) or not all(
        left < right for left, right in zip(values, values[1:])
    ):
        raise ValueError("Van Westendorp bands must remain positive and strictly ascending to cents")
    if values[0] <= _money(floor, "survival floor"):
        raise ValueError("vw_too_cheap must be strictly above the survival floor at cent precision")

    parsed = MarketAnalysisOutput.model_validate(
        {
            **parsed.model_dump(),
            "competitor_stats": stats.model_dump(),
            "van_westendorp": rounded,
        }
    )
    parsed.validate_against_floor(floor)

    comparison_caveat = (
        "The inputs do not record comparable unit quantity or price basis, so equivalence of "
        "the supplied listings cannot be independently confirmed."
    )
    heuristic_caveat = "These bands are heuristic test points based on a small sample of supplied listings. "
    parsed.strategic_positioning_notes = (
        f"{parsed.strategic_positioning_notes.rstrip()} {heuristic_caveat}{comparison_caveat}"
    ).strip()

    if floor >= stats.direct_competitor_price_max:
        parsed.dead_zone_reasoning = (
            f"With a ${floor:.2f} floor and a highest supplied direct listing of "
            f"${stats.direct_competitor_price_max:.2f}, there is no observed standalone price "
            "headroom above the floor. The evidence gap applies across market tiers."
        )
        # Lack of observed headroom is a distinct condition from a viable but awkward middle tier.
        parsed.in_middle_dead_zone = False
        parsed.strategic_positioning_notes = (
            f"{parsed.strategic_positioning_notes.rstrip()} Since supplied listings do not show "
            "prices above the floor, treat above-floor bands as low-confidence hypotheses."
        ).strip()
    return parsed
