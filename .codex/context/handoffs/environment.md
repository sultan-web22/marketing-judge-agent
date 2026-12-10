# Environment and CI handoff

## Delivered

- `requirements.txt` remains the pip-compatible dependency declaration and now includes the
  application's imported `openai` package, Pydantic v2, Streamlit, pytest, pytest-cov and Ruff.
- `requirements.lock.txt` is the generated, exact-version, SHA-256-hashed resolution for a
  reproducible Python 3.12 environment. Refresh it intentionally from `requirements.txt` with
  `uv pip compile --generate-hashes requirements.txt -o requirements.lock.txt`.
- `pyproject.toml` contains only pytest/Ruff configuration, avoiding a second dependency declaration.
- `tests/conftest.py` registers the misspelled legacy fixture module `tests/confest.py`, makes the
  local `tests` package import unambiguous, and blocks real LLM client creation in normal tests.
  Only tests marked `live_llm` and runs with `RUN_LIVE_LLM=1` can make provider calls.
- `.gitignore` excludes Ruff's cache. `README.md` documents both the uv frozen requirements route
  and the existing pip requirements route, app launch, tests, lint and LLM configuration.
- `.github/workflows/ci.yml` checks Python 3.12; checkout and setup-python are pinned to full SHAs,
  and the workflow token only has `contents: read`. Installation checks hashes from the lock file.

## Reproduction

Recommended clean setup:

```bash
uv venv --python 3.12
uv pip sync --require-hashes requirements.lock.txt
.venv/bin/pytest
.venv/bin/ruff check .
```

Pip-compatible setup:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## Verification state

- A clean `.venv` was created with CPython 3.12.16 and the generated 52-package dependency set.
- `.venv/bin/ruff check .` passes after the legacy fixture migration. Ruff config keeps no test-file
  ignores and allows only E402 in `ui/input_form.py`, where the module adjusts `sys.path` before its
  local imports.
- `git diff --check` passes.
- `uv pip sync --require-hashes requirements.lock.txt` passes against the lock file.
- Authoritative baseline, from an isolated archive of baseline `HEAD`, was 39 passed, 1 skipped and
  7 fixture discovery errors. Those errors were caused by `tests/confest.py` not being discovered.
- After fixture migration, the full suite collected 59 tests and reported 53 passed, 1 skipped and 5
  failures, with no fixture setup errors. Four report-writer tests fail in `agents/report_writer.py`
  because a `Decision2PrimaryBundle` is created without required `bundle_units`. One retry test fails
  in `orchestrator.py` when an invalid stress report with empty scenario lists is constructed.
- No test needs live API credentials: LLM calls are mocked in tests. The full suite was run with
  `RUN_LIVE_LLM=0`, no API credentials and no provider calls. The autouse fixture blocks client
  construction by default; only a test explicitly marked `live_llm` and a run with
  `RUN_LIVE_LLM=1` can contact a provider.

## Known app launch blocker

`ui/app.py` still creates legacy `PricingInput` presets at module import with `competitors` and
fraction-valued field names that do not match the root schema. Streamlit launch is blocked until the
owner of app wiring updates those presets; the current README's command records the intended launch
entry point, not a verified working launch.

## Engineering references

- Python virtual environments and recreating an environment from requirements:
  <https://docs.python.org/3/library/venv.html>
- pytest isolation and setup:
  <https://pytest.org/en/stable/getting-started.html>
- Ruff project configuration:
  <https://docs.astral.sh/ruff/configuration/>
- Pydantic install and Pydantic v2 distribution:
  <https://pydantic.dev/docs/validation/dev/get-started/install/>
- GitHub's Python CI and setup-python recommendation:
  <https://docs.github.com/en/actions/tutorials/build-and-test-code/python>
- GitHub Actions least-privilege token permissions:
  <https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax>
- GitHub Actions secure use guidance, including immutable full-SHA action pins:
  <https://docs.github.com/en/actions/reference/security/secure-use>
