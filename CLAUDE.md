# CLAUDE.md

Python package `assignment` (src layout): decides which experiment variant a user sees, logs exposures and
reads the result. Statistical methods live in `experimentation_ab_testing`; test planning in `sample-size-calculator-ab-test`.

## Commands
- Setup: `uv venv .venv && uv pip install -p .venv -e ".[dev]"`
- Test: `.venv/bin/pytest -q` and `node --test tests/js_parity.test.mjs`
- Lint/format: `.venv/bin/ruff check . && .venv/bin/ruff format --check .`
- Simulations (several minutes): `.venv/bin/python sims/run.py`. Writes `sims/results.json` and `demo/results.js`.
  `sims/end_to_end.py` and `sims/sandbox.py` (about 20 minutes) do the same for the pipeline and the sandbox.

## Rules
- Never change how a bucket is computed (`hashing.py`, salt prefixes, hash input order). It would
  reassign every live user. `tests/vectors.json` guards this; don't regenerate it to make a test pass.
- Assignment and the exposure log have no dependencies. `analysis.py` needs `abtest` (the `analysis` extra);
  don't import it from `__init__.py`. Don't write statistics here: add them to `abtest`. It is pinned to a
  commit in `pyproject.toml`.
- `demo/engine.js` mirrors the Python engine and readout, and `demo/sandbox.js` mirrors `sandbox.py`. Change
  both together. `tests/sandbox_runs.json` holds runs both must reproduce exactly.
- All sandbox randomness comes from SHA-256 of the seed and user id. Don't add a random number generator.
- Weights and traffic are whole buckets out of 10,000, never floats.
- Numbers in the docs and the demo come from the JSON files in `sims/`. Don't type in new ones by hand.
- Work on a feature branch. Never commit tokens or company data.
