# Decisions and evidence

Use the project configuration for a Sol High lead and standalone specialist TOMLs for Sol design and review and Luna implementation. Assign bounded paths and acceptance checks. These settings govern coding agents. The application selects its own inference endpoint and model. [Custom agents](https://developers.openai.com/codex/subagents) · [Configuration](https://developers.openai.com/codex/config-reference)

Keep reusable identity, instructions and examples before separately supplied dynamic context. Structured responses still need local validation for cross-input financial invariants. [Prompt engineering](https://developers.openai.com/api/docs/guides/prompt-engineering) · [Structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs)

SRS §3–5 defines the six stages and founder-facing results. The supplied implementation document's VTRs inform the verification milestones. Current enum values, response sizes and validators come from root schemas.py. See [architecture](../../docs/architecture.md) and [Person 2 contracts](../../docs/person-2.md) for consequences.

Use supplied direct listings as descriptive market evidence. A price above the observed maximum needs further buyer evidence, especially when the cost floor leaves no overlap. Keep market positioning qualitative and let the offer stage propose prices that can be stress-tested. [Pricing and merchandising evidence](handoffs/pricing.md) · [Comparable prices guidance](https://www.bls.gov/cpi/factsheets/average-prices.htm)

[Environment decisions](handoffs/environment.md) records packaging, validation, testing and CI sources.

Live local evaluation uses the installed Ollama API with JSON-schema responses and local Python validation. Keep each request bounded and run a single loaded model. Model metadata is checked before generation. Record actual outputs and failures, especially revision behavior and factual claims in report prose. [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs) · [Ollama resource controls](https://docs.ollama.com/faq)

The first 0.5B development probe repeated fixed example prices across different products. Remove the priced offer example from the runtime prompt and keep response structure in the canonical schema and saved fixtures. Rerun the same cases as a development comparison and reserve broader reliability claims for independent evaluations.

Bound application response generation to 1,536 tokens through the documented Ollama-compatible `max_tokens` field. The installed server accepts several OpenAI request shapes, so record endpoint-specific timeouts and incomplete outputs in evaluations. [Supported chat completion fields](https://docs.ollama.com/api/openai-compatibility)
