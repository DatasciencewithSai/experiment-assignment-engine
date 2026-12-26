# Demo script (about 7 minutes)

Open `demo/index.html` in a browser. Keep the whole `demo` folder together.

1. **A real winner (60 s).** Press it and watch the rollout climb from 5% to 100%. Each step up needs a healthy
   split and no rise in errors. The platform ships B, and the page confirms that was right, because you set
   the truth.
2. **Bad launch (60 s).** Purchases go up, but errors triple. The guardrail rolls it back at 5% of traffic.
3. **The peeking trap (90 s).** The variant does nothing. The ordinary test, checked daily, dips under the line
   and calls a winner. mSPRT never does. Then show the bars below: how often that happens over many runs.
4. **Big win, stop early (45 s).** mSPRT ships days before the planned size. Then be fair about the cost: it
   finds fewer small lifts in the same time.
5. **Three variants (45 s).** One winner, one dud, one loser. Compare the corrected and uncorrected bars.
6. **Under the hood (90 s).** Scroll down: one user hashed into a variant, traffic growing without moving
   anyone, and the weak hash that passes the usual check.

Then let them set their own test and press *Same setup, new users* a few times.

## Questions to expect

- **Why not a random number generator?** You would have to store every answer and look it up on every
  request.
- **Why not MD5 or MurmurHash3?** Both pass every check here. SHA-256 is built into Databricks SQL and
  doesn't get flagged by security scanners. Its cost, under a microsecond, is small next to a request.
- **What if I change 50/50 to 80/20 mid-test?** Some users would switch. Start a new experiment instead.
- **Does a fair splitter mean no sample ratio problems?** No. They often come from logging, redirects or
  bots after assignment. Keep checking every test.
- **Why does mSPRT miss more small lifts?** It pays for the freedom to look any day. Use it when stopping early
  matters, such as catching harm. Use the planned size when you can wait.
