# Marketing Judge Agent

Pricing decision support prototype. The current deterministic unit economics and stress testing
engines are under `engines/`; the Streamlit interface starts at `ui/app.py`.

## Requirements

- Python 3.12
- `uv` (recommended) or Python's built-in `venv` and `pip`

## Setup

Create an isolated environment and install the project dependencies:

```bash
uv venv --python 3.12
uv pip sync --require-hashes requirements.lock.txt
```

For a pip-only setup, use the existing requirements workflow:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements.lock.txt
```

The lock file is generated from `requirements.txt` with `uv pip compile`. Refresh it after changing
dependencies with:

```bash
uv pip compile --generate-hashes requirements.txt -o requirements.lock.txt
```

## Tests and lint

```bash
.venv/bin/pytest
.venv/bin/ruff check .
```

## Launch the app

```bash
.venv/bin/streamlit run ui/app.py
```

The sidebar can load the three shared sample presets or accept custom product inputs.

## Configuration

The LLM-backed stages use `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL`. Ordinary
tests block client creation. A test must also carry the `live_llm` marker and `RUN_LIVE_LLM=1` must be
set to allow a provider call. No API credentials are needed to run the mocked test suite. Do not
commit `.env` files or credentials.

## CI

GitHub Actions runs pytest and Ruff on Python 3.12. The workflow has read-only repository token
permissions and pins each action to an immutable commit SHA.

## Current verification

The full suite passed with networking disabled (99 passed, 1 opt-in live-provider test skipped).
Ruff and `git diff --check` passed. Streamlit startup and the three pricing archetypes were verified
with mocked inference.

## Project docs

- [Architecture and integration boundaries](docs/architecture.md)
- [Person 2 implementation contract](docs/person-2.md)
- [Environment and CI handoff](.codex/context/handoffs/environment.md)
