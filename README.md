# experiment-assignment-engine

A small A/B testing platform: it assigns users to variants, rolls tests out in phases, rolls bad ones back, logs
who saw what, and reads the result. A sandbox runs all of it on simulated users, so no real traffic is needed.

![Demo](docs/demo.png)

**Try it:** open `demo/index.html` in a browser. [Demo script](docs/DEMO.md) ·
[Plan and design](docs/PLAN.md) · [Why SHA-256](docs/HASHING.md)

## Sandbox

You choose the true effect; simulated users go through the real engine and control plane; five methods read the
same data, so you can see which ones find the truth.

```bash
pip install -e ".[analysis]"
sandbox --lift 0.10                       # one treatment that truly lifts purchases 10%
sandbox --lift 0.05 --harm 2              # errors triple: watch it roll back
sandbox --lift 0 0.10 -0.10               # three treatments
sandbox --lift 0.20 --decide-by msprt     # stop as soon as mSPRT is sure
```

The page in `demo/` runs the same simulation in the browser, checked day by day against the Python version.

## Use it

```bash
pip install -e .
assign examples/config.json checkout_button user-1042
```

```python
from assignment import Engine, Experiment, equal_split, srm_p_value

engine = Engine(holdout=200)  # 2% of users never enter a test
engine.add(
    Experiment("new_paywall", layer="paywall", variants=equal_split(["control", "treatment"]))
)
engine.ramp("new_paywall", 1_000)  # 10% of the layer
engine.ramp("new_paywall", 5_000)  # 50%; nobody already in the test changes variant

decision = engine.assign("new_paywall", "user-1042")
decision.variant, decision.reason, decision.in_analysis

srm_p_value([5_010, 4_990], [1, 1])  # sample ratio check
```

As a service: `pip install -e ".[api]"`, then `uvicorn assignment.api:app`. `POST /assign` says what to show;
`POST /expose` records that the user reached it. Send both the same body.

## Phased rollout

```python
from assignment import ControlPlane, Experiment, RolloutPlan, Snapshot, equal_split

platform = ControlPlane(path="registry.json")
stages = [[500, 3], [2_500, 3], [10_000, 1]]  # 5% for 3 days, 25% for 3 days, then everyone
platform.create(
    Experiment("new_search", "search", equal_split(["control", "b", "c"])),
    RolloutPlan(stages, guardrail_base=0.05),  # about 5% of users normally hit an error
)
platform.start("new_search")

# Once a day, with totals so far. Returns hold, advance or rollback.
platform.review("new_search", Snapshot(users=[900, 910, 890], guardrail=[45, 47, 44]))
platform.launch("new_search", "b")  # everyone gets b
platform.history  # who did what, when
```

The HTTP service has the same actions under `/experiments`.

## From plan to decision

```bash
pip install -e ".[analysis]"
python examples/end_to_end.py
```

```python
from assignment import ExposureLog
from assignment.analysis import MetricSpec, analyze

log = ExposureLog("exposures.db")
log.log(decision, ts)  # when the user reaches the paywall

result = analyze(
    experiment,
    log.read("new_paywall"),
    outcomes,  # (user id, event name, time, value)
    [
        MetricSpec("purchase rate", "purchase", role="oec"),
        MetricSpec("cancel rate", "cancel", role="guardrail", higher_is_better=False),
    ],
    planned_per_arm=6_693,
)
result.decision  # keep running | invalid | ship | don't ship | inconclusive
```

The statistics come from `abtest`, the library in `experimentation_ab_testing`.

## Recompute an assignment in Databricks SQL

```sql
SELECT user_id,
       CAST(conv(substr(sha2(concat('exp.new_paywall:', user_id), 256), 1, 15), 16, 10) AS BIGINT) % 10000
         AS variant_bucket
FROM users
```

Checked against the Python engine on open-source Spark 4.3, not on a Databricks warehouse.

## Findings from the simulations

| Question | Result |
|---|---|
| Are two tests independent with SHA-256? | 1.0% of 1,000 pairs flagged; chance gives 1% |
| And with FNV-1a, user id first? | 100% flagged, though the 50/50 split looks fine |
| Do users switch variant when traffic grows? | None of 2,001 with two hashes; 989 of 1,994 with one |
| What does reusing a salt do? | 93% false alarms in the simulated case, against 5.5% with a fresh salt |
| Does the full pipeline raise false alarms? | 4.3% of 400 no-effect tests were significant; the target is 5% |
| Does it find a real 15% lift? | 84% of 400 tests; the plan was sized for 80% |
| What if users are logged on assignment? | It finds the same lift 68% of the time |
| What if 10% of treatment logs are lost? | 399 of 400 tests stopped as invalid |
| Is it safe to check an ordinary test every day? | No: 29% false alarms with one variant and 63% with three |
| Is it safe with mSPRT? | Yes: 1.0% and 0.8% |
| What does mSPRT cost? | It finds a 10% lift 50% of the time, against 84% at the planned size |
| What does CUPED add? | It finds the same lift 92% of the time, given useful past data |
| Do three variants need a correction? | Yes: 10% false alarms without one, 3.5% with it |
| Is a launch that triples errors caught? | All 400 were rolled back, 287 of them at 5% of traffic |
| Are healthy tests rolled back by mistake? | 21 of 2,000 |

Run them with `pip install -e ".[sims]"`, then `python sims/run.py`, `python sims/end_to_end.py`
and `python sims/sandbox.py` (about 20 minutes for the last one).

## Related repos

[sample-size-calculator-ab-test](https://github.com/DatasciencewithSai/sample-size-calculator-ab-test) plans
a test, this repo assigns users, and
[experimentation_ab_testing](https://github.com/DatasciencewithSai/experimentation_ab_testing) analyzes it.
