# CLAUDE.md

Python package `assignment` (src layout): decides which experiment variant a user sees.
Test analysis lives in `experimentation_ab_testing`; test planning in `sample-size-calculator-ab-test`.

## Commands
- Setup: `uv venv .venv && uv pip install -p .venv -e ".[dev]"`
- Test: `.venv/bin/pytest -q` and `node --test tests/js_parity.test.mjs`
- Lint/format: `.venv/bin/ruff check . && .venv/bin/ruff format --check .`
- Simulations (several minutes): `.venv/bin/python sims/run.py`. Writes `sims/results.json` and `demo/results.js`.

## Rules
- Never change how a bucket is computed (`hashing.py`, salt prefixes, hash input order). It would
  reassign every live user. `tests/vectors.json` guards this; don't regenerate it to make a test pass.
- The runtime package has no dependencies. numpy, scipy and mmh3 are for tests and simulations only.
- `demo/engine.js` mirrors the Python engine. Change both together.
- Weights and traffic are whole buckets out of 10,000, never floats.
- Numbers in the docs and the demo come from `sims/results.json`. Don't type in new ones by hand.
- Work on a feature branch. Never commit tokens or company data.
