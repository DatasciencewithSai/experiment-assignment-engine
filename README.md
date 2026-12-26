# experiment-assignment-engine

Decides which variant of an A/B test each user sees, logs who actually saw it, and reads the result. The same
user always gets the same answer with no stored assignments, and simulations check every step.

![Demo](docs/demo.png)

**Try it:** open `demo/index.html` in a browser. [Demo script](docs/DEMO.md) ·
[Plan and design](docs/PLAN.md) · [Why SHA-256](docs/HASHING.md)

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

Run them with `pip install -e ".[sims]"`, then `python sims/run.py` and `python sims/end_to_end.py`
(several minutes each).

## Related repos

[sample-size-calculator-ab-test](https://github.com/DatasciencewithSai/sample-size-calculator-ab-test) plans
a test, this repo assigns users, and
[experimentation_ab_testing](https://github.com/DatasciencewithSai/experimentation_ab_testing) analyzes it.
