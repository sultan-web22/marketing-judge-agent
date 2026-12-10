# Person 2 implementation contract

Own `agents/market_analyst.py`, `agents/offer_architect.py`, `ui/decisions_cards.py` and `tests/test_market_offer.py`. Use the root [schemas.py](../schemas.py) and keep the signatures already declared in [orchestrator.py](../orchestrator.py). The [pricing research handoff](../.codex/context/handoffs/pricing.md) explains the evidence behind the proposed approach.

## Market Analyst · FR-04, FR-08, FR-09

`run_market_analyst(raw_input: PricingInput, unit_economics: UnitEconomicsResult) -> MarketAnalysisOutput`

1. Compute `direct_competitor_price_min`, `direct_competitor_price_median` and `direct_competitor_price_max` from the validated 3–5 direct competitor prices. For an even sample, average the two center prices. Preserve legitimate ties and ensure prices are finite. Use one currency and a comparable SKU, quantity and price basis supplied by the operator. The current input has no fields for exchange rates, competitor pack sizes or promotions, so flag comparability uncertainty when known. Substitute alternatives supply qualitative anchors only.
2. Supply Python-computed stats to the structured call. Use the Market Analyst template to map the product into `Budget`, `Mid-Tier / Masstige` or `Luxury` and explain any middle dead zone using the floor, competitor prices, purchase frequency, value driver and known differentiation. Distinguish an awkward middle position without a clear reason to pay the premium from a floor that already exceeds all observed prices. Three to five listings give a descriptive sample of the supplied offers.
3. Return internally modeled, heuristic bands under `van_westendorp`. Run `MarketAnalysisOutput.validate_against_floor` with the engine floor after Pydantic validates the four strictly ascending values. Code owns and attaches the deterministic stats. If the provider returns conflicting copies, retain the computed values and make the mismatch available to internal diagnostics. Verify the final band values are finite and retain their strict ordering after any money rounding.
4. If the floor reaches or exceeds the observed market maximum, explain that the supplied competitors establish no overlap above the floor. Any mandatory bands remain low-confidence hypotheses. A band shifted above the floor never establishes market support or forces downstream approval. Escalate malformed or irreconcilable responses to the orchestration failure path.

## Offer Architect · FR-07, FR-10, NFR-03

`run_offer_architect(raw_input: PricingInput, unit_economics: UnitEconomicsResult, market_analysis: MarketAnalysisOutput, revision_feedback: str | None = None) -> OfferArchitectOutput`

- Ask the model to propose two or three meaningfully distinct candidates with unique stable IDs within the batch. Use only the three `PriceEndingStyle` values in the schema. The displayed hero price must match its ending. Recommend truthful per-use framing based on known servings, units or usage. If duration or use counts are missing, give qualitative or known per-unit framing.
- Keep the hero strictly above the survival floor after rounding. When `single_unit_trap` is true, the default paid-acquisition offer is a multi-pack, minimum order quantity or starter kit with at least two units and a total bundle price at or above `minimum_viable_cart_aov`. Consult `recommended_min_bundle_units` as engine guidance. Use the engine's unit basis for the hero and bundle quantities. Explain any deliberate divergence from the engine's suggested quantity and send it to the stress test.
- Place the free-shipping threshold where the intended viable cart can qualify without converting an uneconomic hero checkout into the default. Use the observed market position and the planned price ladder to motivate each candidate. BNPL is a high-ticket cart recommendation. The existing report uses a $75 cart cutoff and SRS FR-10 describes an approximate $75–$100 band. Coordinate one decision rule with Person 3, including the equality case, so the card, proposal and report agree.
- Parse the batch with the root model. In Python reject blank or repeated IDs, nonfinite amounts, sub-cent prices and hero prices inconsistent with their stated ending before any join or partition. Have the orchestrator call `OfferArchitectOutput.partition_candidates(econ)` before running the stress engine on the surviving candidates. Preserve the original batch for audit and carry rejected IDs and reasons internally. A single survivor can proceed through a per-candidate evaluation without constructing a new `OfferArchitectOutput`, whose cardinality is two to three. An empty partition must reach the deterministic revision or recovery path without a stress-test call for rejected candidates.
- For a Judge revision, pass the new feedback as data. The call has no previous-batch parameter, so feedback must identify the rejected ID, its prior price and quantity, failed scenario and deficit or requested adjustment. Tie proposed adjustments to the cited failure and submit each new price, quantity and checkout treatment for the same validations and a fresh stress test. At approval, check the discounted hero against the floor where standalone sales are allowed and check the discounted trapped cart against the AOV minimum. An undiscounted candidate passing partition is insufficient for FR-11/NFR-03. Leave attempt counting, the approved discount ceiling and final offer selection with Person 3's orchestration and Judge. A model rationale cannot override engine constraints or deterministic results.

## Decision cards · FR-13, NFR-01, NFR-05

`render_decisions_cards(deliverable: FinalDeliverable) -> None`

For `is_viable=True`, render the three approved decisions in order, before the supporting report. Show the hero price, ending and framing; bundle title, units, price, free-shipping threshold and installment guidance; then launch tactic, hard discount maximum and actionable guardrail. Use a clearly visible “Mandatory default” label when `decision_2_bundle.is_mandatory_default` is true. Keep the hero price visible as a reference in that case and make the primary checkout action clear.

For `is_viable=False`, render the recovery headline, minimum adjustment and next steps from `no_viable_offer`. Show supplied reduction percentages when available. Branch on viability before reading any of the three decision objects. Consume the formatted fields from `FinalDeliverable` directly. Keep engine values, rejected candidates, response payloads and internal variable names out of founder-facing cards.

## Verification before integration

| Area | Cases to verify with mocked structured calls |
| --- | --- |
| Market inputs | Direct prices `[19, 28, 24, 32]` give min 19, median 26 and max 32 even with a substitute priced 100. Include an odd sample and ties. Confirm model-echoed stats cannot overwrite canonical values. |
| Market output | Valid response parses into `MarketAnalysisOutput`. Unordered, equal or nonfinite bands fail. The first band at the floor fails. Flag sparse or incomparable evidence, including a floor above observed maximum, without calling heuristic bands survey results. |
| Offers | Valid batch parses into `OfferArchitectOutput`. Reject invalid enums, nonfinite monetary fields and duplicate IDs before matching stress reports. Exercise hero equality with the floor, trap bundle of one unit, bundle one cent under the cart minimum, and a bundle exactly at the cart minimum. Check one valid survivor and no survivors. |
| Revision | Verify the payload includes the actual Judge feedback, changes the rejected offer for the cited reason and re-enters the same guardrails. Check normal, trapped consumable and high-ticket durable scenarios. |
| Cards | Render the approved three-card branch, mandatory/default labeling and a recovery branch with no offer metrics. Inspect serialized public text for leaked state and offer IDs. |

Keep live-provider smoke tests separate from deterministic tests. Before integration, run `python -m pytest -q tests/test_market_offer.py` with the repository runtime dependencies installed. Use the existing run_stress_test(offer, inp, econ) once per survivor. Arrange a Judge test with the original envelope and reports for eligible IDs only.
