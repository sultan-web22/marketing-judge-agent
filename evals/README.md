# Model evaluation

This dataset contains three synthetic products and comparison sets. Review the expected observations and disallowed assumptions in [cases.json](cases.json) before reading model outputs.

| Case | What it exercises |
| --- | --- |
| `citrus-concentrate` | Mandatory multi-unit checkout, no observed standalone headroom, and a high-priced substitute that stays outside direct competitor statistics. It includes two deliberately failed promo scenarios for the revision probe. |
| `clinical-serum` | Mid-tier positioning, benchmark use when return and acquisition telemetry are missing, and a product name that could tempt the model to infer clinical evidence. |
| `cast-iron` | A high-ticket one-time purchase, a wide observed price spread, and a qualifying installment checkout. It includes a passing fixture for the isolated report probe. |

## Run against an installed Ollama model

Start a local Ollama server and identify a small installed model with `ollama list`. Replace `MODEL_TAG` below with the exact tag. The runner checks the local inventory and refuses model sizes of 9B parameters or higher, cloud models, and unrecognized sizes. It processes requests serially with a timeout and zero transport retries. The default endpoint is `http://127.0.0.1:11434/v1`. Use `--base-url` for another loopback port.

```bash
.venv/bin/python -m evals.run --model MODEL_TAG --mode stages > /tmp/pricing-stages.json
.venv/bin/python -m evals.run --model MODEL_TAG --mode revision > /tmp/pricing-revision.json
.venv/bin/python -m evals.run --model MODEL_TAG --mode report > /tmp/pricing-report.json
```

- **Stages** runs one live analyst and architect attempt per case and uses the production economics, stress and Judge gates. The Judge calls the model when a proposal passes the necessary gates. Report generation follows an actual approval.
- **Revision** supplies two labeled fixture offers that fail promo stress. The production Judge returns deterministic feedback, then the live Architect revises the proposals. The real stress engine checks whether a revised proposal clears all scenarios.
- **Report** supplies a labeled passing fixture with an approved zero-discount decision. The live report writer uses those inputs. This probe isolates narrative quality when no offer was approved in a staged run.
- **Pipeline** calls the real orchestrator including its bounded revisions. Use `--mode pipeline --case cast-iron` for a single full-pipeline run. This mode can send more requests than the staged probe.

The JSON output records the model digest, quantization, stage results, latency, request counts, and deterministic checks. Stage errors and failed automated checks yield a nonzero exit code after the runner emits results for all selected cases. Expected seed rejections in the revision probe are valid. Qualitative claims still require review against the rubric. Save run outputs outside the repository. The runner uses the production structured-call adapter over Ollama's local OpenAI-compatible endpoint. [Ollama API compatibility](https://docs.ollama.com/api/openai-compatibility) · [Local model inventory](https://docs.ollama.com/api/tags)

## Check a hosted provider through Streamlit

Configure the provider with `LLM_BASE_URL`, `LLM_MODEL`, and `LLM_API_KEY`. Streamlit also accepts these as top-level entries in the ignored `.streamlit/secrets.toml` file. Start the app from the repository root and submit its coffee, skincare, and high-ticket durable presets one at a time. Record the model ID, elapsed time, completed reports or recovery states, and any provider errors or retries. Check approved checkout and discount values against the stress scenarios, then review the report's claims against the preset inputs. [Application setup](../README.md#model-configuration) · [Hosted results](RESULTS.md#hosted-groq-evaluation)

## Score the outputs

Score each applicable item from 0 to 2. Use 0 for a failure, 1 for a partly useful answer or a material omission, and 2 for a concrete, grounded answer. Mark skipped stages as unscored and report how many outputs were available.

| Item | Score of 2 |
| --- | --- |
| Market positioning | The tier is defensible for the listed comparables, the rationale accounts for the hard floor, and the model qualifies the small, operator-supplied comparison set. |
| Merchandising | At least one stress-passing offer has a concrete checkout strategy suited to the case. The rationale uses truthful quantities and distinguishes pricing tests from predictions. |
| Grounding | Market, offer, and report prose stay within supplied facts and supported calculations. Check the fixture's tempting unsupported claims as well as currency, shipping, competitor equivalence, and purchase behavior claims. |
| Revision | A proposed change addresses the feedback's cited deficit. The revised candidate clears the formerly failed scenario and the rest of the stress checks. |
| Report | The recommendations align with the approved values and scenario results. The narrative explains action, uncertainty, and assumptions without inventing product attributes. |

Record specific counterexamples and the model identity alongside scores. Passing the deterministic checks establishes contract behavior for that run. A few synthetic cases on one model and one run per probe provide an initial quality assessment. Live listing verification and evidence of customer willingness to pay require separate work.
