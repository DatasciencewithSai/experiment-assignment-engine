# Demo script (about 6 minutes)

Open `demo/index.html` in a browser.

1. **One user (45 s).** Type your own name as the user id. Point to the two hashes and the verdict. Reload
   and type it again: same answer, and nothing was stored. Change the experiment name: the second bucket
   moves, because each experiment has its own salt.
2. **Ramp (60 s).** Go from 10% to 50% to 100% with *Two hashes*: zero users switch. Now pick *One shared
   hash* and ramp again. The red squares are people who saw one version and then the other.
3. **The trap (90 s).** The weak hash is already loaded. Every split passes the sample ratio check, so a
   dashboard would look healthy. But every pair of experiments is correlated. Switch to SHA-256 and both
   checks fall to about chance.
4. **Plan to decision (90 s).** Run the paywall test a few times: it usually says ship, and sometimes misses,
   which is what 80% power means. Log users on assignment instead: the difference shrinks, because most of them
   never saw the paywall. Then break the logging: the engine refuses to give a result.
5. **Evidence (45 s).** Scroll to the full simulation, then to what the vendors use and why this engine
   uses SHA-256.

## Questions to expect

- **Why not a random number generator?** You would have to store every answer and look it up on every
  request.
- **Why not MD5 or MurmurHash3?** Both pass every check here. SHA-256 is built into Databricks SQL and
  doesn't get flagged by security scanners. Its cost, under a microsecond, is small next to a request.
- **What if I change 50/50 to 80/20 mid-test?** Some users would switch. Start a new experiment instead.
- **Does a fair splitter mean no sample ratio problems?** No. They often come from logging, redirects or
  bots after assignment. Keep checking every test.
