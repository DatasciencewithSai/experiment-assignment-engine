# Plan

**Goal:** show how the core of an A/B testing platform works: who gets which variant, why the split can
be trusted, and what breaks when it is done badly.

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

1. **Host the service** as a Databricks App beside the sample size calculator, with exposures in a Delta
   table instead of SQLite.
2. **mSPRT on real data.** `analysis.py` still waits for the planned size; the sandbox shows how the
   always-valid test would let it stop early.
3. **More metrics in the sandbox:** revenue per user, delayed outcomes, returning visitors, weekly patterns.
4. **Later:** sticky storage for changing weights mid-test, assignment by household or account,
   balanced (stratified) splits for small samples.

## Not covered

- Someone who appears under two ids (logged out, then logged in) can see two variants. Choose the id
  carefully; hashing cannot fix this.
- The HTTP service has no login or rate limits. It is for demos. Run one process only: two would not see
  each other's registry changes.
- In the sandbox each user visits once and the outcome is known the same day. Real tests are messier.
