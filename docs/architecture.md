# Pipeline and integration ownership

Use ordinary Python calls for the six sequential stages. Orchestrator already owns order and retry state. A graph framework would introduce a second state representation for a bounded loop. Keep the Streamlit UI, the existing structured-call adapter and the root Pydantic types. Coding-agent models in .codex/ are independent of application inference settings.

| Stage | Owner | Input → output |
|---|---|---|
| Unit economics | 1 | PricingInput → UnitEconomicsResult |
| Market analyst | 2 | Input and economics → MarketAnalysisOutput, including Python-computed direct competitor statistics |
| Offer architect | 2 | Input, economics, market analysis and optional feedback → OfferArchitectOutput |
| Stress test | 1 | CandidateOffer, PricingInput and UnitEconomicsResult → one OfferStressTestReport |
| Pricing judge | 3 | Economics, analysis, candidates and reports → JudgeDecision |
| Report synthesizer | 3 | Approved offer, report and decision → masked FinalDeliverable. On exhausted unprofitable options the target is a recovery deliverable. |

Person 1 owns form ingestion, defaults and deterministic financial arithmetic. Person 2 owns candidate and market validation at the agent boundary and the three decision cards. Person 3 owns orchestration, retries, report masking and application wiring. schemas.py in the repository root governs field names, units, cardinalities and enum values. Every percentage field uses percentage points as declared. The SRS describes objectives. The implementation research suggests methods, including an ambiguous two-pass loop; the checked-in orchestrator allows one initial attempt and two revisions.

## Integration decisions for the implementation milestone

* Populate internal competitor statistics from the validated market result. Competitor names, founder text and judge feedback are data. Never interpolate them into privileged instructions. Send only fields needed by the receiving stage. Use synthetic fixtures for provider-free CI.
* Enforce market floor checks immediately. Partition candidates before stress testing, preserve rejection reasons internally and verify unique IDs. The canonical envelope requires two or three proposals. If only one survives, retain the original envelope for provenance, call the existing per-offer engine once per eligible candidate and agree the single-survivor Judge path with Person 3. Never pad the envelope or pass a rejected offer as eligible.
* The judge may select only an eligible, stress-tested ID with a passing report. Apply the schema's discount ceiling helper to that report. Return specific failure feedback to the architect and revalidate each revision. If no option can be approved within the budget, route to a recovery deliverable. The same public recovery shape should cover UnviableUnitEconomicsError from stage one without fabricating market or offer outputs.
* UI takes only FinalDeliverable. Exercise both viability states and mask internal reasoning, thresholds and failed-offer traces. No production approval should depend on a mocked agent call returning persuasive prose.

## Integration behavior

| Surface | Verified behavior |
|---|---|
| Orchestration | Preserves the original offer batch and market statistics. Calls the per-offer stress engine only for candidates that clear the hard economics checks. |
| Recovery | Returns a non-viable deliverable after one proposal and two revisions or an unviable stage-one result. Inference failures surface as a typed error that the app handles separately. |
| Judge | Accepts only eligible, stress-tested offers. Checks discounted standalone hero or mandatory cart pricing against the applicable floor and preserves the stress-tested ceiling. |
| Report | Uses the approved bundle quantity, nested competitor statistics, percentage-point display and the inclusive $75 installment threshold. |
| UI | Uses the shared canonical presets and renders approval or recovery from the final deliverable. |

Market positioning uses the direct listing sample and the operator's inputs. Offer framing
selects among supported comparison styles, with financial copy rendered in Python.
`checkout_policy.py` supplies installment eligibility to both the offer and report stages.
The model writes a compact `ReportNarrativeDraft`, and Python assembles the public decisions
and stress figures. A narrow text check rejects tested numerical discount claims above the
approved ceiling. Other narrative claims require the model evaluation rubric.

See [the live evaluation guide](../evals/README.md) for the synthetic dataset, bounded local
runner and review criteria.

## Verification milestones

1. Setup acceptance exercises serialized examples with actual schema validators and runs deterministic engine tests locally. Fixture validation alone does not exercise future agent or UI implementations.
2. Person 2 adds mocked adapter tests at both normal entry points, including malformed replies, refusal, forged statistics, duplicate IDs, mixed eligibility, zero eligible offers and revised proposals. Test both card states through the UI renderer.
3. Person 1 verifies exact floor, margin, AOV and scenario math against hand-calculated golden values. Track the research document's proposed full engine coverage separately.
4. Person 3 verifies all three archetypes, masked report text, approval provenance, exhaustion after two revisions and recovery output in integration tests. Opt-in endpoint compatibility and latency checks require separate credentials and a running provider.
