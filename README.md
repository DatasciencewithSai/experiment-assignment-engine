# experiment-assignment-engine

Decides which variant of an A/B test each user sees. The same user always gets the same answer, nothing is
stored per user, and simulations check that the split is fair and that tests don't interfere.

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

As a service: `pip install -e ".[api]"`, then `uvicorn assignment.api:app` and `POST /assign`.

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

Run them with `pip install -e ".[sims]"` and `python sims/run.py` (several minutes).

## Related repos

[sample-size-calculator-ab-test](https://github.com/DatasciencewithSai/sample-size-calculator-ab-test) plans
a test, this repo assigns users, and
[experimentation_ab_testing](https://github.com/DatasciencewithSai/experimentation_ab_testing) analyzes it.
