# Marketing Judge Agent

Marketing Judge Agent helps direct-to-consumer teams choose a launch price, a primary cart, and a safe discount limit. It combines market analysis and offer proposals from a language model with financial checks calculated in Python.

## What you get

- **Hero price** with a pricing ending and a customer-facing comparison.
- **Primary cart** with the bundle price and quantity, free-shipping threshold, and installment guidance. The app flags when paid acquisition needs a bundle as the default checkout.
- **Launch rules** with the recommended pricing tactic and maximum discount.
- **Recovery steps** when the proposed offers fail the launch checks.

## Run locally

Install the locked dependencies with Python 3.12 and start Streamlit from the repository root.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements.lock.txt
.venv/bin/streamlit run ui/app.py
```

Load a coffee, skincare, or high-ticket durable preset from the sidebar, or enter your own costs and three to five direct competitor prices. Select **Analyze Pricing** to run the pipeline.

Market context comes from the listings you enter. Use current prices for equivalent products and align the pack size, currency, shipping and promotion terms before comparing them.

### Model configuration

Submitting an analysis requires a running OpenAI-compatible endpoint that supports structured responses. The default configuration targets local Ollama. Set these shell environment variables before starting Streamlit to use a different endpoint or model.

| Variable | Purpose | Default |
| --- | --- | --- |
| `LLM_BASE_URL` | API base URL | `http://localhost:11434/v1` |
| `LLM_MODEL` | Model name served by the endpoint | `qwen2.5:7b` |
| `LLM_API_KEY` | API key or local placeholder | `ollama` |

Keep API credentials out of version control.

## How pricing decisions are made

1. The economics engine calculates the minimum price and identifies when a single-unit cart loses money.
2. The market analyst summarizes observed direct competitor prices and explains the product's positioning and the headroom above its survival floor.
3. The offer architect proposes two or three offers. Candidates that clear the hard economics checks are stress-tested under base, promotion, and higher acquisition-cost scenarios.
4. The judge reviews eligible offers and applies the discount ceiling. It can request up to two revisions. An approved offer becomes the founder report. If no offer clears the launch checks, the app returns recovery steps.

## Tests and lint

```bash
RUN_LIVE_LLM=0 .venv/bin/python -m pytest
.venv/bin/ruff check .
```

The default suite uses mocked inference and covers the pricing engines, offer eligibility, retry and recovery behavior, report formatting, and Streamlit. GitHub Actions runs pytest and Ruff on Python 3.12. With a provider configured, run the live smoke test using `RUN_LIVE_LLM=1 .venv/bin/python -m pytest -m live_llm`.

## Repository guide

| Path | Responsibility |
| --- | --- |
| [`engines/`](engines/) | Unit economics and per-offer stress tests |
| [`agents/`](agents/) and [`prompts/`](prompts/) | Structured inference and agent instructions |
| [`orchestrator.py`](orchestrator.py) and [`schemas.py`](schemas.py) | Pipeline control and shared data contracts |
| [`ui/`](ui/) | Streamlit form, decision cards, and detailed report |
| [`tests/`](tests/) | Unit, integration, and optional live-provider tests |

See the [architecture notes](docs/architecture.md) for stage boundaries and the [environment handoff](.codex/context/handoffs/environment.md) for dependency lock maintenance.

## Model evaluation

The synthetic evaluation cases and review rubric cover positioning, offer quality, factual claims, and response to Judge feedback. The runner uses actual local inference, checks installed model metadata, and records failed stages as well as successful outputs.

See [the evaluation guide](evals/README.md) and [recorded findings](evals/RESULTS.md). Market comparisons depend on the listings supplied by the operator. Narrative quality depends on the chosen model and needs evaluation before using its recommendations.
