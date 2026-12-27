# Plan

**Goal:** show how the core of an A/B testing platform works: who gets which variant, why the split can
be trusted, and what breaks when it is done badly.

## Start here (27 December 2026)

Everything under [Status](#status) is built, tested and on `main`. It all runs on simulated data.

- **Live demo:** <https://datasciencewithsai.github.io/experiment-assignment-engine/demo/>, published by
  GitHub Pages. Pages must be set to the `main` branch, `/ (root)` folder. If the page's first heading is
  not "Experimentation sandbox", it is publishing an old branch.
- **Try it locally:** open `demo/index.html` and keep the whole folder together, or run
  `sandbox --lift 0.10`.
- **Next piece:** not chosen yet. The candidates are under [Next](#next), with a suggested first pick.

| Repo | Its job |
|---|---|
| `experiment-assignment-engine` (this one) | Assign, roll out, log exposures, simulate, demo |
| [`experimentation_ab_testing`](https://github.com/DatasciencewithSai/experimentation_ab_testing) | `abtest`: all the A/B test statistics. This repo installs it at a pinned commit |
| [`causal_inference_observational`](https://github.com/DatasciencewithSai/causal_inference_observational) | `causal`: methods for changes that can't be randomized |
| [`sample-size-calculator-ab-test`](https://github.com/DatasciencewithSai/sample-size-calculator-ab-test) | Planning tools: Streamlit calculator and MCP server |

Still open across the repos: sample size math exists in three versions. See `docs/REPO_PLAN.md` in
`experimentation_ab_testing`.

## How a decision is made

1. **Can this user be in the test?** Is the experiment running, does the user match the targeting, and are
   they outside the global holdout?
2. **Is the user in the traffic?** Hash the layer's salt with the user id into a bucket from 0 to 9,999.
   The experiment owns some of the layer's buckets.
3. **Which variant?** Hash the experiment's own salt with the user id into a second bucket.

| Decision | Why |
|---|---|
| Calculate, don't store | Any server gives the same answer with no lookup |
| Two separate hashes | Adding traffic never moves a user between variants |
| A salt per experiment, reuse rejected | Tests stay independent, and old effects don't leak into new tests |
| Layers | Tests in one layer never share a user; tests in different layers overlap freely |
| 10,000 buckets, whole-number weights | 0.01% steps and no rounding errors |
| Traffic can only grow, stopped tests can't restart | Shrinking or restarting would mix exposed users back in |
| QA overrides are excluded from analysis | Hand-picked users are not random |

## How a result is read

| Decision | Why |
|---|---|
| Log on exposure, not assignment | Users who never reach the change only add noise |
| Count outcomes only after first exposure | Earlier events can't be caused by the test |
| Same length of time per user (optional) | Late arrivals don't look worse just because they had less time |
| No ship decision before the planned size | The tests are fixed-horizon; stopping at a good moment inflates false alarms |
| Sample ratio check at any time | Broken logging should stop a test early |
| Several treatments share the error rate | More arms would otherwise mean more false alarms |

## How a test is run

| Decision | Why |
|---|---|
| Registry with an audit trail | Anyone can see who changed what, and when |
| Phased rollout keeps the split equal at every stage | Only the share of traffic grows, so stages can be pooled safely |
| Move up only after enough days with healthy checks | A bad change reaches few people |
| Harm checked daily with mSPRT | An ordinary test checked daily would roll back good changes too often |
| Harm or a broken split rolls back automatically | Everyone gets the default; the test can't restart |
| One to three treatments, with a stricter level | More arms would otherwise mean more false alarms |

## Status

- [x] Hash functions, with the choice explained in [HASHING.md](HASHING.md)
- [x] Engine: layers, ramps, targeting, holdout, overrides
- [x] Command line and small HTTP service
- [x] Exposure log: first exposure per user; drops QA overrides and anyone who saw two variants
- [x] Analysis: exposures and outcomes into the `abtest` scorecard, with one decision
- [x] Control plane: registry, layers, phased rollout, automatic rollback, launch, audit trail
- [x] Sandbox: simulated users with a chosen true effect, and five analysis methods on the same data
- [x] Simulations: fair split, independence, ramp stability, salt reuse, full pipeline against a known truth
- [x] Interactive demo, with a script in [DEMO.md](DEMO.md)

## Next

1. **Causal inference mode in the sandbox (suggested first).** Some launches can't be randomized, such as a
   change that reaches everyone in one market at once. Simulate one with a true effect you choose, then
   compare methods against that truth.
   - Start with difference-in-differences and propensity weighting: `causal` already has both.
   - Include a case where each method fails, such as markets that were already on different trends.
   - Later: synthetic control and regression discontinuity, once they are added to `causal`.
   - Done when repeated runs show how often each method finds the truth, as `sims/sandbox.py` does now.
2. **More realistic simulation:** revenue per user, outcomes that arrive days later, returning visitors,
   weekly patterns.
3. **mSPRT on real data.** `analysis.py` still waits for the planned size; the sandbox shows how the
   always-valid test would let it stop early.
4. **Databricks for the data half.** Store exposures in a Delta table and run the analysis there. Assignment
   itself belongs next to the product, where it can answer in milliseconds.
5. **Later:** sticky storage for changing weights mid-test, assignment by household or account,
   balanced (stratified) splits for small samples.

## Not covered

- Someone who appears under two ids (logged out, then logged in) can see two variants. Choose the id
  carefully; hashing cannot fix this.
- The HTTP service has no login or rate limits. It is for demos. Run one process only: two would not see
  each other's registry changes.
- In the sandbox each user visits once and the outcome is known the same day. Real tests are messier.
