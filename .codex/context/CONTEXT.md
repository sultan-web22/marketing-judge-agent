# Repository map

Root schemas.py owns every cross-stage type. The local SRS/ directory holds the supplied reference documents. Use the root validators and architecture notes for the current contracts. Financial pricing floors, bundle checks, stress scenarios and discount limits are enforced in Python.

| Owner | Surface and handoff |
|---|---|
| Person 1 | benchmarks.py, engines/unit_economics.py and stress_test.py, ui/input_form.py. Converts PricingInput to UnitEconomicsResult and tests each proposed offer. |
| Person 2 | agents/market_analyst.py, agents/offer_architect.py and ui/decisions_cards.py, plus tests/test_market_offer.py. Preserve orchestrator interfaces and consume FinalDeliverable in cards. |
| Person 3 | orchestrator.py, agents/llm_client.py, pricing_judge.py, report_writer.py and report UI. Owns retry loop and masked deliverable. |

Compute economics → analyze market → propose offers → stress test → judge → synthesize. A rejection returns feedback to the architect for at most two revisions. Inspect orchestrator.py before changing a call boundary.

The analyst uses supplied direct listing statistics and qualitative positioning. The report model drafts prose using approved facts, while the application sets the public financial fields. Use the [local evaluation runner](../../evals/README.md) to measure actual model behavior separately from the mocked suite.

Use [the board](BOARD.md) for current status, [research](RESEARCH.md) for decisions and sources, and [the Person 2 contract](../../docs/person-2.md) for implementation acceptance.
