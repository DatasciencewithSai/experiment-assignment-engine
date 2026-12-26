# Which hash, and why

**Choice: SHA-256, first 60 bits, modulo 10,000.** MurmurHash3 and MD5 are sound alternatives.
Plain FNV-1a is not safe for assignment.

## What vendors use

| Platform | Hash | Buckets | Source |
|---|---|---|---|
| Optimizely | MurmurHash | 10,000 | [docs](https://docs.developers.optimizely.com/experimentation/v4.0.0-full-stack/docs/how-bucketing-works) |
| Statsig | SHA-256 | 10,000 (1,000 for layers) | [docs](https://docs.statsig.com/sdks/how-evaluation-works) |
| LaunchDarkly | SHA-1 (in Ruby SDK 6.2.2; docs don't name it) | 100,000 | [source](https://www.rubydoc.info/gems/launchdarkly-server-sdk/6.2.2/LaunchDarkly/Impl/EvaluatorBucketing), [docs](https://launchdarkly.com/docs/home/experimentation/traffic-assignment) |
| Amplitude | MurmurHash3 | 100 for enrollment | [docs](https://amplitude.com/docs/api/content/feature-experiment/under-the-hood/experiment-randomization) |
| GrowthBook | FNV-1a applied twice (version 2) | 10,000 | [spec](https://docs.growthbook.io/lib/build-your-own) |

GrowthBook's spec says its first version, a single FNV-1a, caused bias when experiments ran in parallel.

## What the research says

- **[Kohavi et al., 2009](https://scispace.com/pdf/controlled-experiments-on-the-web-survey-and-practical-guide-n6mrvhks0b.pdf)**
  lists what an assignment method must do: no bias between variants, the same answer on every visit, and
  no correlation between experiments. Of the hashes they tried, only MD5 showed no correlation. SHA-256
  came close, with a problem only when five experiments were combined.
- **[Golyaev, 2018](https://www.degruyterbrill.com/document/doi/10.1515/jbnst-2018-0006/html)** (abstract
  only) found good results for MD5 and weaker ones for SHA-512 on two industry data sets.
- **[Li et al., 2022](https://arxiv.org/abs/2212.08771)** (Wish) found FNV assignments dependent across
  experiments, while MD5 and SpookyHash were independent.
- **[Tang et al., 2010](https://research.google/pubs/pub36500/)** (Google) describes layers: one hash per
  layer, so tests in different layers overlap independently.

## What we measured

Share of runs that fail at the 1% level. A sound hash should fail about 1% of the time. Sequential user ids
and neighbouring experiment names, 20,000 users per run.

| Hash | 50/50 split (1,000) | 100-bin uniformity (1,000) | Two experiments independent (1,000) | Five together (300) |
|---|---|---|---|---|
| **SHA-256** | 1.7% | 0.9% | 1.0% | 0.3% |
| SHA-512 | 1.6% | 1.0% | 1.1% | 2.0% |
| MD5 | 0.9% | 0.5% | 0.5% | 0.3% |
| MurmurHash3 | 1.0% | 0.8% | 0.7% | 0.0% |
| FNV-1a, experiment then user | 0.0% | **23.6%** | **34.1%** | **91.7%** |
| FNV-1a, user then experiment, 1,000 buckets | 0.5% | 0.1% | **100%** | **100%** |

For the first four, every 99% confidence interval includes 1%, so these runs don't separate them. The last
row matters most: **its splits look perfect, so a sample ratio check never catches it.** It uses the same
hash, input order and bucket count as GrowthBook's version 1.

We also repeated the five-experiment test for SHA-256 at the 2009 paper's scale of one million sequential
ids: 0 of 40 runs failed. We did not see the problem they reported. That doesn't prove theirs wrong, since
their exact inputs aren't published and 40 runs could miss a small effect.

## Why SHA-256 over the other two

- **It can be checked in SQL.** Databricks SQL has `sha2`, so an analyst can recompute any assignment. MD5
  is built in too; standard MurmurHash3 of a string is not.
- **No security questions.** Assignment isn't a security feature, but scanners often flag MD5.
- **Speed isn't the limit.** About 0.5 microseconds per hash in Python here, against 0.1 for MurmurHash3.
  If you assign in a very hot path, use MurmurHash3.
