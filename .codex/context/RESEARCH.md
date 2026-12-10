# Decisions and evidence

Use standalone specialist TOMLs with explicit models and effort. The CLI catalog (codex debug models, 0.169.0) advertises low through max for all selected models. Sol and Astra additionally advertise ultra. Verify again with the installed CLI when changing models or clients. A single lead and bounded specialists keep iteration costs visible. Use Astra for integration, Sol medium for design, Sol high for review and Luna low or medium for scoped work. [Custom agents](https://developers.openai.com/codex/subagents) · [Configuration](https://developers.openai.com/codex/config-reference) · [Model guidance](https://developers.openai.com/api/docs/guides/latest-model)

Keep reusable identity, instructions and examples before separately supplied dynamic context. Structured responses still need local validation for cross-input financial invariants. [Prompt engineering](https://developers.openai.com/api/docs/guides/prompt-engineering) · [Structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs)

SRS §3–5 defines the six stages and founder-facing results. The supplied implementation document's VTRs inform the verification milestones. Current enum values, response sizes and validators come from root schemas.py. See [architecture](../../docs/architecture.md) and [Person 2 contracts](../../docs/person-2.md) for consequences.

[Pricing and merchandising evidence](handoffs/pricing.md) covers comparable offers, survey methodology, bundling, checkout experiments and the limits of transferring those results to a new SKU. [Environment decisions](handoffs/environment.md) records packaging, validation, testing and CI sources.
