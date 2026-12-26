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

## Status

- [x] Hash functions, with the choice explained in [HASHING.md](HASHING.md)
- [x] Engine: layers, ramps, targeting, holdout, overrides
- [x] Command line and small HTTP service
- [x] Simulations: fair split, independence, ramp stability, salt reuse
- [x] Interactive demo, with a script in [DEMO.md](DEMO.md)

## Next

1. **Exposure log.** Record a user when they actually see the variant, not when they are assigned. Results
   should be read from exposures.
2. **Results.** Feed exposures to the scorecard in `experimentation_ab_testing`, which makes the demo
   end to end: plan, assign, expose, analyze, decide.
3. **Host the service** as a Databricks App beside the sample size calculator.
4. **Later:** sticky storage for changing weights mid-test, assignment by household or account,
   balanced (stratified) splits for small samples.

## Not covered

- Someone who appears under two ids (logged out, then logged in) can see two variants. Choose the id
  carefully; hashing cannot fix this.
- The HTTP service has no login or rate limits and reads its config once at startup. It is for demos.
