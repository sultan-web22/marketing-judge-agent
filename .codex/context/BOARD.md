# Work board

| Work | Owner | Status and dependency |
|---|---|---|
| Baseline, source precedence, model configuration | Lead + initial Luna auditor | Verified. Lead maintains shared context. |
| Research, Person 2 contracts and prompts | Sol medium | Delivered in docs/person-2.md, prompts/ and handoffs/pricing.md. |
| Local development, dependency lock, CI | Luna | Hash-locked Python 3.12 environment and offline CI gates delivered. See handoffs/environment.md. |
| Canonical test data | Luna | Canonical fixtures and migrated legacy suites delivered. Full suite reaches application code without setup errors. |
| Preparation review | Sol high | Verified the twelve-pack viable card against all three engine scenarios. Twelve Person 2 contract tests passed before implementation. |
| Market Analyst | Person 2 | Uses direct-only statistics, qualitative positioning, structured response validation and observed price headroom. |
| Offer Architect | Person 2 · Luna high | Implemented batch validation, deterministic checkout guidance and Judge feedback forwarding. The original two-to-three candidate envelope stays available for partitioning and audit. |
| Decision cards | Person 2 · Luna medium | Implemented approved and recovery states with literal founder-facing text and clear mandatory checkout guidance. |
| Behavioral and integration tests | Team | 107 passed with networking disabled and 1 opt-in live smoke skipped. Includes pricing, recovery, report grounding and evaluation-runner regressions. |
| Person 2 integration and review | Sol high lead and Sol high reviewer | Person 2 modules passed independent handoff review. |
| Runner, recovery, Judge, report and startup | Person 3 integration fixes | Completed. Offline suite passed with 99 passed and 1 opt-in live-provider test skipped. The Streamlit app starts and AppTest verified approval and recovery through the real runner with mocked inference. [Integration behavior](../../docs/architecture.md#integration-behavior) |
| Local model evaluation | Lead | Completed 28 real requests on 0.5B and 1.5B models. Both failed reliability checks, including false narrative claims. Dataset, rubric and saved outputs are under evals/. See [findings](../../evals/RESULTS.md). |
| Harness instructions | Lead | Project default is Sol High. Worker instructions support bounded application implementation and tests. Shared context reflects completed implementation. |

## Person 2 handoff

- The architect and report use the inclusive $75 installment rule for the primary cart. [Report rule](../../agents/report_writer.py)
- Founder-facing value framing uses the candidate's prices and known bundle quantity. [Offer contract](../../docs/person-2.md#offer-architect--fr-07-fr-10-nfr-03)
- The runner uses `partition_candidates` before stress-testing each survivor. It preserves the original candidate envelope for Judge review and bounds offer revisions to two. [Person 2 contract](../../docs/person-2.md#offer-architect--fr-07-fr-10-nfr-03)
