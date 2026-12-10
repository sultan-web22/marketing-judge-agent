# Model evaluation findings

## Hosted Groq evaluation

On 2026-12-10, `openai/gpt-oss-120b` ran against the three built-in Streamlit presets at application commit `eb94bc2`. Streamlit AppTest selected each preset and submitted the pricing form using live Groq inference and the production pricing pipeline. Timing starts at form submission and includes report rendering and any provider retries. [Preset inputs](../benchmarks.py) · [Streamlit entry point](../ui/app.py)

The initial skincare and durable submissions completed in 35.43 s and 69.29 s. Skincare returned three HTTP 200 responses, one HTTP 400, and two HTTP 429s. Durable returned four HTTP 200 responses and four HTTP 429s. The evaluation script failed to save the reports while serializing the Streamlit table. The skincare prices below come from a recorded repeat. The initial durable report's approval or recovery details are unavailable.

| Preset | Result | Hero price | Primary cart | Maximum launch discount | Elapsed |
| --- | --- | ---: | --- | ---: | ---: |
| Nile Roast Cold Brew | Approved | $10.99 | 9 units for $79.99 | 45% | 20.6 s |
| Lumina Vitamin C Glow Serum | Approved | $59.99 | 2 units for $109.99 | 20% | 56.61 s |
| Aether Cast-Iron Dutch Oven | Initial submission completed, capture failed | Unavailable | Unavailable | Unavailable | 69.29 s |

The skincare report disclosed the assumed 4% return rate and $25 acquisition cost. It used the four supplied direct listings ($44–$78, median $60) and flagged the need for buyer validation. All six standalone and bundle stress checks passed. Standalone net profit per order was $16.35 at base, $7.97 under the configured promotion, and $8.85 when acquisition cost rose 30%. The optional duo qualified for installments and the $100 free-shipping threshold. The repeat submission received five HTTP 200s and three HTTP 429s. Coffee received four HTTP 200s and one HTTP 429.

The first durable repeat hit AppTest's 75-second deadline and returned after 80.12 s. Groq returned two HTTP 200s, two HTTP 400s, and four HTTP 429s. The second repeat ended after 54.6 s with no deliverable after two HTTP 200s, two HTTP 400s, and two HTTP 429s. The two proposals that reached the deterministic stress engine in that last run both failed the standalone promotion and acquisition-cost scenarios. Their bundle scenarios all passed.

| Durable proposal | Standalone base profit | Standalone promo profit | Standalone ad-spike profit | Overall |
| --- | ---: | ---: | ---: | --- |
| First tested | $1.91 | −$14.13 | −$11.59 | Fail |
| Second tested | $9.94 | −$7.30 | −$3.56 | Fail |

These live checks captured approved reports for coffee and skincare. The durable approval or recovery record remains incomplete, and repeated provider throttling materially increased latency.

## Local Ollama evaluation

The tested small models need further work before their narrative recommendations are dependable. A completed structured response can contain a false claim even when the Python-owned prices and stress figures are correct.

### Method

On 2026-12-10, the lead ran 28 actual model requests across three synthetic products, a revision probe and an isolated report probe. The evaluation used the production agents and real economics, stress and Judge code. The report probe used a labeled, passing fixture to isolate report writing. The revision probe used labeled failing fixtures and the production Judge's feedback.

The system Ollama service was stopped and required administrator authentication. A separate local server ran on port 11435 using downloaded Q4_K_M versions of qwen2.5:0.5b and qwen2.5:1.5b. Only one model was loaded, with four CPU threads, a 4,096-token context and one concurrent request. Reported model memory was about 484 MB and 1.2 GB respectively.

These were development cases. Prompt changes were tested on the same dataset, so the results provide an initial assessment with visible counterexamples. Broader reliability needs an independent dataset and repeated runs.

### Observations

| Probe | 0.5B | 1.5B |
| --- | --- | --- |
| Positioning | Chose Luxury for all three products. Serum fell outside the predefined review range. | Also chose Luxury for all three. Cast-iron reasoning falsely described 67.35 as above 105. |
| Initial offers | Copied the fixed prompt example across all products. One case had a stress-passing proposal. | After removal of the fixed example, citrus had two stress-passing proposals. Serum offer generation timed out and cast-iron failed the price-ending check. |
| Revision | Repeated both failing fixture quotes without repairing the deficits. A later development rerun timed out. | Timed out on the same Judge feedback probe. |
| Report | Invented a 100% discount against a locked 0% ceiling. | The isolated report falsely said the passing Dutch oven was unprofitable on paid ads and confused the installment cutoff with the installment offer. |
| Financial output | Python rejected invalid candidates and kept the public decision figures deterministic. | One citrus offer reached live Judge approval and report synthesis. Its narrative falsely called a $99 bundle within a $4.50–$5.75 listing range. |

The final report probe's actual Dutch-oven profits were $79.31, $52.71 and $67.91 per order across the three scenarios. The narrative's contrary profitability statement demonstrates why schema conformance and locked figures alone cannot certify useful advice.

The operator-supplied competitor prices were used throughout. Listing dates, product equivalence, pack sizes, currencies and shipping terms require operator verification.

### Changes informed by the runs

- Removed the priced offer example from the runtime prompt after observing direct copying. The next 0.5B run produced distinct prices for serum and cast iron, while other quality failures remained.
- Reduced report inference to four narrative fields and strengthened factual instructions. Approved cards and stress numbers are assembled in Python.
- Added rejection of the tested numerical discount claims above the approved ceiling, with an exemption for exact supplied stress-scenario labels. This is a narrow check. Other false narrative claims remain possible.
- Bounded application generation using Ollama's documented max_tokens field. Earlier timeout probes used an ineffective max_completion_tokens request field. The final isolated 1.5B report used max_tokens and completed in about 20 seconds.

### Evidence

The [JSON records](results/) preserve outputs, failures, model digests, fixture labels and timing. Files with v2 record the second 0.5B development pass after removal of the priced example. Later records also include source hashes. Earlier files predate that instrumentation. Client timeouts in those runs include any time spent queued at the single-request server.

The current application default qwen2.5:7b was not evaluated. No 9B model was loaded. Neither evaluated small model is qualified by these results. Use the [rubric and runner](README.md) to evaluate a chosen model before relying on its prose.
