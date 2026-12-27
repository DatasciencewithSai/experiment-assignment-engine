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
- **Next piece:** causal inference mode. The [design](#design-causal-inference-mode) is a proposal; no code yet.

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

1. **Causal inference mode in the sandbox.** Some launches can't be randomized, such as a change that reaches
   everyone in one market at once. Simulate one with a true effect you choose, then compare methods against
   that truth. See the [design](#design-causal-inference-mode).
2. **More realistic simulation:** revenue per user, outcomes that arrive days later, returning visitors,
   weekly patterns.
3. **mSPRT on real data.** `analysis.py` still waits for the planned size; the sandbox shows how the
   always-valid test would let it stop early.
4. **Databricks for the data half.** Store exposures in a Delta table and run the analysis there. Assignment
   itself belongs next to the product, where it can answer in milliseconds.
5. **Later:** sticky storage for changing weights mid-test, assignment by household or account,
   balanced (stratified) splits for small samples.

## Design: causal inference mode

**Update, 27 December:** the simulated launches, scoring and demo now live in `causal_inference_observational`, on the
branch `claude/dress-rehearsal`. They go further than this design: twelve methods, and a rule that picks one or
refuses. Build steps 2 to 4 below are covered there, so don't build them here too. Step 1 is still needed.

Status: partly superseded. It answers one question: when a launch can't be randomized, which method finds the true
effect, and when does it mislead you?

### Two launches to simulate

| | Market launch | Opt-in feature |
|---|---|---|
| What happens | Everyone in some markets gets the change on one day | Users choose whether to turn it on |
| Why a simple comparison misleads | Launch markets differ, and the season changes for everyone | Active users opt in more, and buy more anyway |
| Data | Purchase rate per market per day, before and after | One row per user: past activity, opted in, bought |
| Simple comparison | Before vs after; launch vs other markets | Opted in vs not |
| Method | Difference-in-differences | Propensity weighting |
| Must be true | Both groups would have moved in parallel | Everything that drives both opting in and buying is logged |
| Truth to score against | Effect on launch markets, in percentage points | Average effect on all users, in percentage points |

### Scenarios

| Launch | Scenario | What it should show |
|---|---|---|
| Market | No effect | Simple comparisons call a win; difference-in-differences does not |
| Market | Real effect | It finds the right size |
| Market | **Fails:** launch markets already growing faster | It credits the old trend to the launch |
| Market | One launch market | The usual clustered interval is far too narrow |
| Opt-in | No effect | The simple comparison calls a win; weighting does not |
| Opt-in | Real effect | It finds the right size |
| Opt-in | **Fails:** motivation drives both and is never logged | It is still wrong, and the balance check looks perfect |

Each method also shows its own warning sign: a pretend launch date inside the "before" period, and the balance
of past activity before and after weighting. Show how often each warning fires when the method is wrong.
A quiet check is not proof.

### How methods are scored

Run every scenario many times and report, for each method, with a 95% interval on each rate:

- **Average error:** the mean estimate minus the truth.
- **Coverage:** how often the 95% interval contains the truth. It should be about 95%.
- **False alarms:** how often it calls an effect when there is none. It should be about 5%.
- **Found it:** how often it calls the right direction when the effect is real.

### Decisions

| Decision | Why |
|---|---|
| Fix the small-sample interval in `causal` first | `diff_in_diff` uses clustered errors with a normal cutoff, which is too narrow with few markets. A prototype gave false alarms well above 5% with three launch markets, and most of the time with one |
| The fix: one before/after change per market, compared with a pooled t-test | It held close to 5% in the prototype, even with one launch market. It assumes markets are equally noisy, so say so in the docstring |
| Estimators stay in `causal`, installed at a pinned commit | Same rule as `abtest`: no statistics in this repo |
| A new module, `causal_sandbox.py` | These launches don't use assignment, rollout or exposure logs |
| Randomness from SHA-256, as in the sandbox | The same seed always gives the same run |
| The demo page shows saved runs at first | Weighting refits its model for every bootstrap draw, which is a lot to mirror in JavaScript |

### Build order

1. In `causal`: the market-level interval, with tests at one, three and ten launch markets.
2. Here: the market launch, its scenarios and tests.
3. Here: the opt-in feature, its scenarios and tests.
4. Here: `sims/causal.py`, which writes the scores, then the demo page that reads them.

**Done when** the saved runs show both methods near 95% coverage where their assumption holds, and visibly
wrong where it doesn't.

**Not in this version:** staggered launches, synthetic control, regression discontinuity, revenue outcomes, and
users with no comparable opposite (poor overlap).

## Not covered

- Someone who appears under two ids (logged out, then logged in) can see two variants. Choose the id
  carefully; hashing cannot fix this.
- The HTTP service has no login or rate limits. It is for demos. Run one process only: two would not see
  each other's registry changes.
- In the sandbox each user visits once and the outcome is known the same day. Real tests are messier.
