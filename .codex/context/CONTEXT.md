# Repository map

Baseline e4af8cf on master. Root schemas.py owns every cross-stage type. The local SRS/ directory holds the supplied reference documents. Consult root validators for executable constraints. SRS 3.1 requires zero-telemetry defaults, a floor and bundle guardrail, three scenarios, bounded revision and masked founder output.

| Owner | Surface and handoff |
|---|---|
| Person 1 | benchmarks.py, engines/unit_economics.py and stress_test.py, ui/input_form.py. Converts PricingInput to UnitEconomicsResult and tests each proposed offer. |
| Person 2 | agents/market_analyst.py, agents/offer_architect.py and ui/decisions_cards.py, plus tests/test_market_offer.py. Preserve orchestrator interfaces and consume FinalDeliverable in cards. |
| Person 3 | orchestrator.py, agents/llm_client.py, pricing_judge.py, report_writer.py and report UI. Owns retry loop and masked deliverable. |

Compute economics → analyze market → propose offers → stress test → judge → synthesize. A rejection returns feedback to the architect for at most two revisions. Inspect orchestrator.py before changing a call boundary. Existing mocked tests do not certify production viability.

Baseline plain pytest failed to import engines. With PYTHONPATH=. full collection lacked openai and streamlit. Engine/stress/judge subset had 31 passes and four missing-fixture errors. The baseline did not discover tests/confest.py and had no lint config. Under the final locked dependencies, an isolated archive of the baseline collected 39 passes, one opt-in skip and seven missing-fixture errors. Preserve existing contributors’ code.

Use [the board](BOARD.md) for current status, [research](RESEARCH.md) for decisions and sources, and [the Person 2 contract](../../docs/person-2.md) for implementation acceptance.
