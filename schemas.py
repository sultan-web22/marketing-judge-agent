from enum import Enum
from typing import List, Optional, Tuple
from pydantic import BaseModel, ConfigDict, Field, model_validator


# ==============================================================================
# 0. SHARED ENUMS (Controlled vocabulary to prevent typos in tests & prompts)
# ==============================================================================

class ProductCategory(str, Enum):
    SKINCARE = "skincare"
    FOOD_BEVERAGE = "food_beverage"
    APPAREL = "apparel"
    SUPPLEMENTS = "supplements"
    HOME_GOODS = "home_goods"
    OTHER = "other"


class PurchaseFrequency(str, Enum):
    CONSUMABLE = "consumable"
    ONE_TIME_DURABLE = "one_time_durable"


class ValueDriver(str, Enum):
    FUNCTIONAL_UTILITY = "functional_utility"
    EMOTIONAL_STATUS = "emotional_status"


class MarketTier(str, Enum):
    BUDGET = "Budget"
    MID_TIER = "Mid-Tier / Masstige"
    LUXURY = "Luxury"


class ScenarioName(str, Enum):
    BASE_CASE = "Base Case"
    PROMO_CASE = "Promo Case (15%-20% Off)"
    AD_SPIKE_CASE = "Ad-Spike Case (+30% CAC)"


class PriceEndingStyle(str, Enum):
    CHARM_99 = ".99 Charm"
    CHARM_95 = ".95 Charm"
    WHOLE_PRESTIGE = "Whole Prestige"


class LaunchTactic(str, Enum):
    FULL_PRICE_SKIMMING = "Full-Price Skimming"
    WELCOME_CODE_PENETRATION = "Welcome Code Penetration"


# ==============================================================================
# 1. MEMBER 1 SCHEMAS: INPUTS & DETERMINISTIC CODE ENGINES
# Files: benchmarks.py, engines/unit_economics.py, engines/stress_test.py, ui/input_form.py
# ==============================================================================

class CompetitorItem(BaseModel):
    name: str = Field(..., min_length=1)
    price: float = Field(..., gt=0)


class PricingInput(BaseModel):
    """User inputs from UI (FR-01 to FR-04) — All percentages standardized to 0-100."""
    product_name: str = Field(..., min_length=2)
    category: ProductCategory
    purchase_frequency: PurchaseFrequency
    value_driver: ValueDriver
    units_per_pack_default: int = Field(default=1, ge=1)

    landed_cogs_per_unit: float = Field(..., gt=0)
    fulfillment_shipping_per_order: float = Field(..., ge=0)

    # Zero-Telemetry Optional Fields (FR-03)
    expected_return_rate_pct: Optional[float] = Field(
        default=None, ge=0.0, le=90.0, description="0 to 100 scale (e.g., 8.0 for 8%)"
    )
    estimated_cac: Optional[float] = Field(
        default=None, gt=0.0, description="Paid acquisition CAC (> 0)"
    )

    future_wholesale_margin_buffer_pct: float = Field(
        default=35.0, ge=0.0, le=70.0, description="0 to 100 scale (e.g., 35.0 for 35%)"
    )
    planned_promo_discount_buffer_pct: float = Field(
        default=15.0, ge=0.0, le=50.0, description="0 to 100 scale (e.g., 15.0 for 15%)"
    )

    # Strict separation between 3-5 direct competitors and non-category substitutes
    direct_competitors: List[CompetitorItem] = Field(
        ..., min_length=3, max_length=5, description="3 to 5 direct category competitors"
    )
    substitute_alternatives: List[CompetitorItem] = Field(
        default_factory=list, max_length=5, description="Non-category substitutes (separate from median math)"
    )


class UnitEconomicsResult(BaseModel):
    """Deterministic Code Engine #1 output (engines/unit_economics.py) - Masked from end user."""
    applied_return_rate_pct: float = Field(..., ge=0.0, le=90.0)
    applied_cac: float = Field(..., gt=0.0)
    assumed_defaults_notes: List[str] = Field(default_factory=list)
    payment_gateway_fee_pct: float = Field(default=2.9, ge=0.0, le=20.0)

    survival_floor_price: float = Field(..., gt=0)
    target_retail_price_with_wholesale: float = Field(..., gt=0)

    # FR-06: Both single-unit contribution and multi-unit bundle order margin
    single_unit_contribution_at_floor: float
    order_margin_at_bundle: float

    # Optional minimum_viable_cart_aov enforced ONLY when single_unit_trap is True
    single_unit_trap: bool
    minimum_viable_cart_aov: Optional[float] = Field(default=None, gt=0)
    recommended_min_bundle_units: int = Field(default=1, ge=1)

    @model_validator(mode="after")
    def validate_trap_aov_consistency(self) -> "UnitEconomicsResult":
        if self.single_unit_trap and self.minimum_viable_cart_aov is None:
            raise ValueError("minimum_viable_cart_aov must be computed (> 0) when single_unit_trap is True.")
        if not self.single_unit_trap and self.minimum_viable_cart_aov is not None:
            raise ValueError("minimum_viable_cart_aov must be None when single_unit_trap is False.")
        return self


class ScenarioResult(BaseModel):
    """Single scenario output inside stress-test engine."""
    scenario: ScenarioName
    effective_revenue: float
    total_variable_costs: float
    net_profit_per_order: float
    net_margin_pct: float
    break_even_roas: float
    passed: bool


class OfferStressTestReport(BaseModel):
    """Deterministic Code Engine #2 output (engines/stress_test.py)."""
    offer_id: str
    hero_scenarios: List[ScenarioResult] = Field(..., min_length=3, max_length=3)
    bundle_scenarios: List[ScenarioResult] = Field(..., min_length=3, max_length=3)
    max_safe_discount_pct: float = Field(..., ge=0.0, le=100.0)
    overall_passed: bool


# ==============================================================================
# 2. MEMBER 2 SCHEMAS: MARKET ANALYST & OFFER ARCHITECT AGENTS
# Files: agents/market_analyst.py, agents/offer_architect.py, ui/decisions_cards.py
# ==============================================================================

class VanWestendorpBands(BaseModel):
    """Willingness-to-pay thresholds (strictly ascending and strictly above Survival Floor)."""
    vw_too_cheap: float = Field(..., gt=0)
    vw_bargain: float = Field(..., gt=0)
    vw_getting_expensive: float = Field(..., gt=0)
    vw_too_expensive: float = Field(..., gt=0)

    @model_validator(mode="after")
    def validate_strict_ascending_order(self) -> "VanWestendorpBands":
        if not (
            self.vw_too_cheap
            < self.vw_bargain
            < self.vw_getting_expensive
            < self.vw_too_expensive
        ):
            raise ValueError("Van Westendorp boundaries must be strictly ascending (<).")
        return self

    def validate_above_survival_floor(self, survival_floor_price: float) -> None:
        """FR-09: Enforces that willingness-to-pay thresholds sit strictly above survival_floor_price."""
        if self.vw_too_cheap <= survival_floor_price:
            raise ValueError(
                f"vw_too_cheap ({self.vw_too_cheap}) must be strictly above "
                f"survival_floor_price ({survival_floor_price})."
            )


class DeterministicCompetitorStats(BaseModel):
    """Computed deterministically in Python code before passing to Agent #1 (NFR-02)."""
    direct_competitor_price_min: float = Field(..., gt=0)
    direct_competitor_price_median: float = Field(..., gt=0)
    direct_competitor_price_max: float = Field(..., gt=0)


class MarketAnalysisOutput(BaseModel):
    """LLM Agent #1 output (agents/market_analyst.py)."""
    recommended_tier: MarketTier
    competitor_stats: DeterministicCompetitorStats
    in_middle_dead_zone: bool
    dead_zone_reasoning: str
    van_westendorp: VanWestendorpBands
    strategic_positioning_notes: str

    def validate_against_floor(self, survival_floor_price: float) -> None:
        """FR-09 helper for orchestrator after Agent #1 returns."""
        self.van_westendorp.validate_above_survival_floor(survival_floor_price)


class CandidateOffer(BaseModel):
    """Single candidate pricing offer from LLM Agent #2."""
    offer_id: str
    hero_unit_price: float = Field(..., gt=0)
    ending_style: PriceEndingStyle
    per_use_framing: str

    bundle_name: str
    bundle_units: int = Field(..., ge=1)
    bundle_price: float = Field(..., gt=0)

    free_shipping_threshold: float = Field(..., gt=0)
    enable_bnpl: bool
    merchandising_rationale: str

    def check_economics(self, econ: UnitEconomicsResult) -> List[str]:
        """
        Returns violation reasons without aborting other candidates.
        Uses '<=' on hero_unit_price so zero-contribution boundary prices are rejected.
        """
        violations: List[str] = []
        if self.hero_unit_price <= econ.survival_floor_price:
            violations.append(
                f"hero_unit_price ({self.hero_unit_price}) <= survival_floor_price ({econ.survival_floor_price})"
            )
        if econ.single_unit_trap:
            if self.bundle_units < 2:
                violations.append(
                    f"bundle_units ({self.bundle_units}) < 2 while single_unit_trap is True (FR-07)"
                )
            if econ.minimum_viable_cart_aov is not None and self.bundle_price < econ.minimum_viable_cart_aov:
                violations.append(
                    f"bundle_price ({self.bundle_price}) < minimum_viable_cart_aov ({econ.minimum_viable_cart_aov})"
                )
        return violations


class OfferArchitectOutput(BaseModel):
    """LLM Agent #2 output (agents/offer_architect.py)."""
    candidates: List[CandidateOffer] = Field(..., min_length=2, max_length=3)

    def partition_candidates(
        self, econ: UnitEconomicsResult
    ) -> Tuple[List[CandidateOffer], List[Tuple[CandidateOffer, List[str]]]]:
        """
        Non-destructive filter: keeps valid candidates and returns rejected ones with reasons.
        Orchestrator must check if `valid` is empty before passing to Stress Test / Judge.
        """
        valid: List[CandidateOffer] = []
        rejected: List[Tuple[CandidateOffer, List[str]]] = []
        for offer in self.candidates:
            reasons = offer.check_economics(econ)
            if reasons:
                rejected.append((offer, reasons))
            else:
                valid.append(offer)
        return valid, rejected


# ==============================================================================
# 3. MEMBER 3 SCHEMAS: JUDGE, ORCHESTRATION STATE & FINAL DELIVERABLE
# Files: agents/pricing_judge.py, agents/report_writer.py, orchestrator.py, app.py
# ==============================================================================

class JudgeDecision(BaseModel):
    """LLM Agent #3 output (agents/pricing_judge.py)."""
    approved: bool
    selected_offer_id: Optional[str] = None
    revision_feedback_for_architect: Optional[str] = None
    launch_tactic_name: LaunchTactic
    approved_max_discount_ceiling_pct: float = Field(..., ge=0.0, le=100.0)
    judge_reasoning: str

    def enforce_discount_ceiling(self, stress_report: OfferStressTestReport) -> None:
        """
        Enforces that approved_max_discount_ceiling_pct never exceeds the deterministic
        max_safe_discount_pct computed by Code Engine #2.
        """
        if self.approved_max_discount_ceiling_pct > stress_report.max_safe_discount_pct:
            raise ValueError(
                f"Judge approved_max_discount_ceiling_pct ({self.approved_max_discount_ceiling_pct}%) "
                f"exceeds deterministic max_safe_discount_pct ({stress_report.max_safe_discount_pct}%)."
            )


class InternalPipelineState(BaseModel):
    """
    Full internal orchestration state in (orchestrator.py).
    Strictly isolated from end-user UI (NFR-01).

    TEAM RULE (NFR-04): Always check `if state.retry_count < 2:` BEFORE incrementing
    `state.retry_count += 1`. Because `validate_assignment=True` and `le=2` are set,
    incrementing when `retry_count` is already 2 will raise a Pydantic ValidationError.
    """
    model_config = ConfigDict(validate_assignment=True)

    raw_input: PricingInput
    unit_economics: UnitEconomicsResult
    competitor_stats: Optional[DeterministicCompetitorStats] = None
    market_analysis: Optional[MarketAnalysisOutput] = None
    offer_candidates: Optional[OfferArchitectOutput] = None
    rejected_candidates_log: List[str] = Field(default_factory=list)
    all_candidates_failed_economics: bool = Field(default=False)
    stress_tests: List[OfferStressTestReport] = Field(default_factory=list)
    judge_verdict: Optional[JudgeDecision] = None
    retry_count: int = Field(default=0, ge=0, le=2)
    revisions_exhausted: bool = Field(default=False)


# --- Clean User-Facing Deliverable Schemas (Agent #4 -> UI) ---

class Decision1HeroPrice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    retail_price_formatted: str
    price_ending_strategy: PriceEndingStyle
    per_use_value_framing: str


class Decision2PrimaryBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_mandatory_default: bool
    bundle_title: str
    bundle_units: int = Field(..., ge=1)
    bundle_price_formatted: str
    free_shipping_threshold_formatted: str
    bnpl_recommendation: str


class Decision3LaunchRulebook(BaseModel):
    model_config = ConfigDict(extra="forbid")

    launch_pricing_tactic: LaunchTactic
    hard_max_discount_ceiling: str
    guardrail_warning: str


class StressTestTableRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_label: str
    net_profit_formatted: str
    net_margin_formatted: str
    status_badge: str


class NoViableOfferRecovery(BaseModel):
    """
    Explicit 4th / fallback outcome when all candidate offers fail economic/stress
    constraints and retries are exhausted—avoids fabricated prices or raw crashes.
    """
    model_config = ConfigDict(extra="forbid")

    no_profitable_price_possible: bool = True
    headline_message: str
    minimal_adjustment_required: str
    required_cogs_reduction_pct: Optional[float] = Field(default=None, gt=0.0, le=100.0)
    required_cac_reduction_pct: Optional[float] = Field(default=None, gt=0.0, le=100.0)
    actionable_next_steps: List[str] = Field(..., min_length=1)


class FinalDeliverable(BaseModel):
    """
    The sole output rendered in (app.py).
    Either `is_viable=True` with all 3 Final Decisions + 3-row stress table,
    or `is_viable=False` with `no_viable_offer` explaining the exact cost/CAC fix needed.
    """
    model_config = ConfigDict(extra="forbid")

    is_viable: bool = Field(default=True)

    # FR-13: The 3 Final Decisions (present when is_viable=True)
    decision_1_hero: Optional[Decision1HeroPrice] = None
    decision_2_bundle: Optional[Decision2PrimaryBundle] = None
    decision_3_rulebook: Optional[Decision3LaunchRulebook] = None

    # FR-14: Detailed Supporting Report
    executive_summary: str
    unit_economics_health_summary: str
    single_unit_warning_callout: Optional[str] = None
    competitor_positioning_summary: str
    stress_test_matrix: List[StressTestTableRow] = Field(default_factory=list, max_length=3)
    merchandising_checklist: List[str] = Field(default_factory=list)
    assumed_benchmarks_disclosure: List[str] = Field(default_factory=list)

    # Explicit non-viable / recovery path when no profitable price works under current inputs
    no_viable_offer: Optional[NoViableOfferRecovery] = None

    @model_validator(mode="after")
    def validate_viability_state(self) -> "FinalDeliverable":
        if self.is_viable:
            if not (self.decision_1_hero and self.decision_2_bundle and self.decision_3_rulebook):
                raise ValueError("All 3 decisions are required when is_viable is True.")
            if len(self.stress_test_matrix) != 3:
                raise ValueError("stress_test_matrix must contain exactly 3 rows when is_viable is True.")
            if self.no_viable_offer is not None:
                raise ValueError("no_viable_offer must be None when is_viable is True.")
        else:
            if self.no_viable_offer is None:
                raise ValueError("no_viable_offer is required when is_viable is False.")
        return self
