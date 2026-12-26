// The Python sandbox (src/assignment/sandbox.py) for the browser. Same users, same draws, same run.
// tests/js_parity.test.mjs replays runs saved by Python and compares every day.
(function (root) {
  const A = root.Assign, Z80 = 0.8416212335729143;
  const Z = [0, 1.959963984540054, 2.241402727604947, 2.3939797998185104]; // two-sided, by treatments
  const MIN_EVENTS = 20, MIN_USERS = 50, DEFAULT = [[500, 3], [2500, 3], [5000, 2], [10000, 1]];

  function equalSplit(names) {
    const base = Math.floor(10000 / names.length), extra = 10000 % names.length;
    return Object.fromEntries(names.map((n, i) => [n, base + (i < extra ? 1 : 0)]));
  }
  function sampleSize(p1, mde, k) {
    const p2 = p1 * (1 + mde), m = (p1 + p2) / 2;
    const s = Z[k] * Math.sqrt(2 * m * (1 - m)) + Z80 * Math.sqrt(p1 * (1 - p1) + p2 * (1 - p2));
    return Math.ceil(s * s / (p2 - p1) ** 2);
  }
  function binomial8(u, p) {
    let term = 1, k = 0;
    for (let i = 0; i < 8; i++) term *= 1 - p;
    let total = term;
    while (u >= total && k < 8) { k++; term = term * (9 - k) / k * (p / (1 - p)); total += term; }
    return k;
  }
  const normalP = (z) => A.chi1(z * z);
  const upper = (z) => z >= 0 ? normalP(z) / 2 : 1 - normalP(z) / 2;
  // Upper tail of chi-square for 1 to 3 degrees of freedom
  function chiTail(x, df) {
    if (df === 1) return A.chi1(x);
    if (df === 2) return Math.exp(-x / 2);
    return A.chi1(x) + Math.sqrt(2 * x / Math.PI) * Math.exp(-x / 2);
  }
  function srm(users, weights) {
    const n = users.reduce((a, b) => a + b, 0);
    if (n < MIN_USERS) return 1;
    return chiTail(users.reduce((s, u, i) => {
      const e = n * weights[i] / 10000;
      return s + (u - e) ** 2 / e;
    }, 0), users.length - 1);
  }
  const variance = (xa, na, xb, nb) => {
    const a = xa / na, b = xb / nb;
    return a * (1 - a) / na + b * (1 - b) / nb;
  };
  function ztest(xa, na, xb, nb) {
    const v = variance(xa, na, xb, nb);
    return v ? normalP((xb / nb - xa / na) / Math.sqrt(v)) : 1;
  }
  function msprt(xa, na, xb, nb, tau, prev) {
    const v = variance(xa, na, xb, nb), t = tau * tau, d = xb / nb - xa / na;
    if (!v) return prev;
    const lr = Math.sqrt(v / (v + t)) * Math.exp(d * d * t / (2 * v * (v + t)));
    return Math.min(prev, 1 / lr);
  }
  const call = (p, alpha, effect) =>
    p > alpha || effect === 0 ? "no difference" : effect > 0 ? "better" : "worse";
  // sums: [n, y, yy, x, xx, xy]
  function cuped(a, b, level) {
    const t = a.map((v, i) => v + b[i]), [n, y, yy, x, xx, xy] = t;
    const theta = (xy - x * y / n) / (xx - x * x / n);
    const part = ([m, sy, syy, sx, sxx, sxy]) => {
      const vy = syy - sy * sy / m, vx = sxx - sx * sx / m, c = sxy - sx * sy / m;
      return { mean: sy / m - theta * (sx / m), v: (vy - 2 * theta * c + theta * theta * vx) / (m - 1) / m };
    };
    const A1 = part(a), B1 = part(b), effect = B1.mean - A1.mean;
    const p = normalP(effect / Math.sqrt(A1.v + B1.v));
    const vyAll = yy - y * y / n, c = xy - x * y / n;
    return { p, call: call(p, level, effect), variance_reduction: theta * c / vyAll };
  }
  function bayes(xa, na, xb, nb, level) {
    const post = (x, n) => {
      const a = x + 1, b = n - x + 1, s = a + b;
      return [a / s, a * b / (s * s * (s + 1))];
    };
    const [ma, va] = post(xa, na), [mb, vb] = post(xb, nb);
    const chance = 1 - upper((mb - ma) / Math.sqrt(va + vb)), sure = 1 - level / 2;
    return { chance_better: chance,
      call: chance > sure ? "better" : chance < 1 - sure ? "worse" : "no difference" };
  }

  // Yields after every simulated day, so the page can draw as it goes.
  function* run(input) {
    const s = { arms: [{ name: "B", lift: 0.1, harm: 0 }], base: 0.1, guardrail_base: 0.05, mde: 0.1,
      users_per_day: 4000, stages: DEFAULT, decide_by: "planned", lost: 0, layer: "paywall",
      alpha: 0.05, seed: 1, max_days: 120, ...input };
    const names = ["control", ...s.arms.map((a) => a.name)], k = s.arms.length, level = s.alpha / k;
    const planned = sampleSize(s.base, s.mde, k), variants = equalSplit(names);
    const weights = Object.values(variants), first = s.layer === "checkout" ? 4000 : 0;
    const exp = { key: "sandbox", layer: s.layer, variants, slots: [[first, first + s.stages[0][0]]] };
    const zero = () => Array(k + 1).fill(0);
    const n = zero(), x = zero(), bad = zero(), sums = names.map(() => Array(6).fill(0));
    const seq = Array(k).fill(1), harm = Array(k).fill(1), peek = Array(k).fill(null), ms = Array(k).fill(null);
    const history = [
      { at: 1, action: "created", detail: `${k + 1} variants in layer ${s.layer}` },
      { at: 1, action: "started", detail: `${s.stages[0][0] / 100}% of traffic` }];
    const out = { scenario: s, names, planned_per_arm: planned, days: [], decision: null, methods: [], history };
    let stage = 0, inStage = 0, user = 0, fixed = null;
    for (let day = 1; day <= s.max_days; day++) {
      const share = s.stages[stage][0];
      for (let j = 0; j < s.users_per_day; j++) {
        const unit = `${s.seed}-${user++}`, d = A.assign(exp, unit);
        if (d.variant === null) continue;
        const arm = names.indexOf(d.variant), w = A.words(`sim.${s.seed}:${unit}`), u = (i) => (w[i] >>> 0) / 4294967296;
        if (arm && u(4) < s.lost) continue;
        const habit = s.base * (u(0) < 0.2 ? 4.2 : 0.2);
        const lift = arm ? s.arms[arm - 1].lift : 0, extra = arm ? s.arms[arm - 1].harm : 0;
        const bought = +(u(1) < habit * (1 + lift)), pre = binomial8(u(3), habit), t = sums[arm];
        n[arm]++; x[arm] += bought; bad[arm] += u(2) < s.guardrail_base * (1 + extra);
        t[0]++; t[1] += bought; t[2] += bought; t[3] += pre; t[4] += pre * pre; t[5] += pre * bought;
      }
      const today = Array(k).fill(1);
      for (let i = 0; i < k; i++) {
        const b = i + 1;
        if (!Math.min(n[0], n[b]) || x[0] + x[b] < MIN_EVENTS) continue;
        const effect = x[b] / n[b] - x[0] / n[0];
        today[i] = ztest(x[0], n[0], x[b], n[b]);
        seq[i] = msprt(x[0], n[0], x[b], n[b], s.mde * s.base, seq[i]);
        if (!peek[i] && today[i] <= s.alpha) peek[i] = { day, call: call(today[i], s.alpha, effect) };
        if (!ms[i] && seq[i] <= level) ms[i] = { day, call: call(seq[i], level, effect) };
      }
      // Daily review: split first, then harm, then move up a stage
      const srmP = srm(n, weights);
      let problem = srmP < 0.0005 ? "sample ratio mismatch" : "";
      if (!problem) for (let i = 0; i < k; i++) {
        const b = i + 1;
        if (!Math.min(n[0], n[b]) || bad[0] + bad[b] < MIN_EVENTS) continue;
        if (bad[b] / n[b] > bad[0] / n[0])
          harm[i] = msprt(bad[0], n[0], bad[b], n[b], 0.5 * s.guardrail_base, harm[i]);
        if (harm[i] <= level) problem = problem || `guardrail harmed by ${names[b]}`;
      }
      inStage++;
      if (problem) history.push({ at: day, action: "rolled back", detail: problem });
      else if (stage < s.stages.length - 1 && inStage >= s.stages[stage][1]) {
        inStage = 0;
        exp.slots = [[first, first + s.stages[++stage][0]]];
        history.push({ at: day, action: "advanced", detail: `${s.stages[stage][0] / 100}% of traffic; all checks passed` });
      }
      out.days.push({ day, share, users: [...n], buyers: [...x], errors: [...bad], p: today,
        always_valid_p: [...seq], srm_p: srmP, harm_p: [...harm] });
      if (problem) {
        if (!out.decision) out.decision = { day, winner: null,
          result: problem === "sample ratio mismatch" ? "invalid" : "rolled back" };
        break;
      }
      const reached = Math.min(...n) >= planned;
      if (reached) fixed = today.map((p, i) => ({ day, call: call(p, level, x[i + 1] / n[i + 1] - x[0] / n[0]), p }));
      if (!out.decision && (reached || s.decide_by === "msprt")) {
        const calls = (s.decide_by === "planned" ? fixed : ms).map((m) => m ? m.call : "");
        let best = -1;
        calls.forEach((c, i) => {
          if (c === "better" && (best < 0 || x[i + 1] / n[i + 1] > x[best + 1] / n[best + 1])) best = i;
        });
        if (best >= 0) out.decision = { result: "ship", winner: names[best + 1], day };
        else if (calls.every((c) => c === "worse")) out.decision = { result: "don't ship", winner: null, day };
        else if (reached) out.decision = { result: "inconclusive", winner: null, day };
      }
      if (reached) break;
      yield out;
    }
    const last = out.days[out.days.length - 1].day;
    if (!out.decision) out.decision = { result: "keep running", winner: null, day: last };
    const dec = out.decision;
    out.history = history.filter((h) => h.at <= dec.day);
    if (dec.result === "ship") out.history.push({ at: dec.day, action: "launched", detail: `${dec.winner} for everyone` });
    if (["don't ship", "inconclusive"].includes(dec.result)) out.history.push({ at: dec.day, action: "stopped", detail: dec.result });
    out.methods = s.arms.map((a, i) => ({
      arm: a.name, truth: call(0, 1, a.lift), peek: peek[i], msprt: ms[i], planned: fixed ? fixed[i] : null,
      cuped: fixed ? { day: last, ...cuped(sums[0], sums[i + 1], level) } : null,
      bayes: fixed ? { day: last, ...bayes(x[0], n[0], x[i + 1], n[i + 1], level) } : null,
    }));
    out.done = true;
    yield out;
  }
  function simulate(input) { let last; for (const o of run(input)) last = o; return last; }
  root.Sandbox = { run, simulate, sampleSize };
})(typeof window === "undefined" ? globalThis : window);
