// The sandbox at the top of the page. The simulation itself is in sandbox.js.
{
  const $ = (id) => document.getElementById(id), fmt = (n) => n.toLocaleString("en-US");
  const pct = (x, d = 1) => (x * 100).toFixed(d) + "%";
  const signed = (x) => (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x * 100).toFixed(1) + "%";
  const ROLLOUT = {
    phased: [[500, 3], [2500, 3], [5000, 2], [10000, 1]],
    careful: [[100, 2], [500, 3], [2000, 3], [5000, 2], [10000, 1]],
    all: [[10000, 1]],
  };
  const PRESETS = [
    ["A real winner", { arms: [[10, 0]] }],
    ["The peeking trap", { arms: [[0, 0]], seed: 24 }],
    ["Bad launch", { arms: [[5, 200]], seed: 5 }],
    ["Broken logging", { arms: [[0, 0]], lost: 10 }],
    ["Three variants", { arms: [[0, 0], [10, 0], [-10, 0]], users: 6000, seed: 5 }],
    ["Big win, stop early", { arms: [[20, 0]], by: "msprt", seed: 2 }],
  ];
  const calm = matchMedia("(prefers-reduced-motion:reduce)").matches;
  let arms = [], seed = 1, token = 0, last = null, shown = 0;

  function drawArms() {
    $("arms").innerHTML = arms.map(([l, h], i) => `<div class="arm"><b>${"BCD"[i]}</b>
      <label for="lift${i}">Purchases, %<input type="number" id="lift${i}" min="-50" max="50" step="1" value="${l}"></label>
      <label for="harm${i}">Errors, %<input type="number" id="harm${i}" min="-100" max="400" step="10" value="${h}"></label>
      <button type="button" data-del="${i}" aria-label="Remove variant ${"BCD"[i]}" ${arms.length < 2 ? "disabled" : ""}>×</button></div>`).join("");
    $("addarm").disabled = arms.length === 3;
  }
  const keep = () => { arms = arms.map((_, i) => [+$("lift" + i).value, +$("harm" + i).value]); };
  function load(p) {
    arms = p.arms.map((a) => [...a]);
    seed = p.seed || 1;
    $("s-base").value = 10; $("s-mde").value = 10; $("s-users").value = p.users || 4000;
    $("s-lost").value = p.lost || 0; $("s-roll").value = "phased"; $("s-layer").value = "paywall";
    $("s-by").value = p.by || "planned";
    drawArms();
  }
  function read() {
    keep();
    for (const el of document.querySelectorAll(".set input[type=number]"))
      if (el.value === "" || !el.checkValidity())
        throw [el, `${el.labels[0].firstChild.data.trim()}: use a number from ${el.min} to ${el.max}` +
          (el.validity.stepMismatch ? ` in steps of ${el.step}.` : ".")];
    const cap = $("s-layer").value === "checkout" ? 6000 : 10000;
    let stages = ROLLOUT[$("s-roll").value].filter(([s]) => s < cap);
    stages = [...stages, [cap, 1]];
    return { arms: arms.map(([l, h], i) => ({ name: "BCD"[i], lift: l / 100, harm: h / 100 })), stages,
      base: $("s-base").value / 100, mde: $("s-mde").value / 100, users_per_day: +$("s-users").value,
      lost: $("s-lost").value / 100, layer: $("s-layer").value, decide_by: $("s-by").value, seed };
  }

  const RESULT = { ship: "Ship ", "don't ship": "Don’t ship", inconclusive: "Inconclusive",
    invalid: "Rolled back", "rolled back": "Rolled back", "keep running": "Out of time" };
  function why(r) {
    const d = r.decision, truth = Object.fromEntries(r.scenario.arms.map((a) => [a.name, a.lift]));
    const real = r.scenario.arms.some((a) => a.lift > 0), day = r.days[d.day - 1];
    if (d.result === "ship") return truth[d.winner] > 0
      ? `Right call: ${d.winner} truly lifts purchases by ${pct(truth[d.winner], 0)}.`
      : `A false alarm: ${d.winner} is not better. This happens now and then, even to a sound method.`;
    if (d.result === "invalid") return "The groups are too uneven for the planned split, so logging is broken. No result can be trusted.";
    if (d.result === "rolled back") return `A variant raised errors, and was caught at ${day.share / 100}% of traffic. Everyone is back on the original.`;
    if (d.result === "don't ship") return "Every variant did worse than control.";
    if (d.result === "keep running") return "The test needs more visitors than it got in 120 days.";
    return real ? "The real effect was missed this time." : "Right call: no variant is better.";
  }
  function phase(r) {
    const s = r.scenario.stages, now = r.days[r.days.length - 1], end = Math.min(r.decision?.day ?? now.day, now.day);
    const bad = r.decision && ["invalid", "rolled back"].includes(r.decision.result);
    const count = s.map(([b]) => r.days.filter((d) => d.share === b && d.day <= end).length);
    $("stg").className = "stg" + (bad ? " bad" : "");
    $("stg").innerHTML = s.map(([b, days], i) => {
      const need = i === s.length - 1 ? Math.max(count[i], 4) : days;
      const full = i === s.length - 1 && r.decision && count[i] ? 100 : Math.min(100, count[i] / need * 100);
      return `<div class="${full ? "on" : ""}" style="flex:${need} 1 48px"><i style="width:${full}%"></i><span>${b / 100}%</span></div>`;
    }).join("");
  }
  function chart(r) {
    const svg = $("pv"), W = svg.clientWidth, H = 290, L = 56, R = 14, T = 14, B = 30;
    if (!W) return;
    const k = r.scenario.arms.length, i = Math.min(shown, k - 1), days = r.days;
    const span = Math.max(days.length, r.done ? 2 : 14), low = 1e-4;
    const X = (d) => L + (d - 1) / (span - 1 || 1) * (W - L - R);
    const Y = (p) => T + Math.log10(Math.max(p, low)) / Math.log10(low) * (H - T - B);
    const line = (f) => days.map((d, j) => `${j ? "L" : "M"}${X(d.day).toFixed(1)} ${Y(d[f][i]).toFixed(1)}`).join("");
    const level = 0.05 / k, cut = Y(level);
    const step = Math.max(1, Math.ceil(span / (W < 480 ? 6 : 12)));
    let g = `<rect x="${L}" y="${cut}" width="${W - L - R}" height="${H - B - cut}" fill="#b8f5d0" opacity=".45"/>`;
    for (const p of [1, 0.1, 0.01, 0.001, 0.0001])
      g += `<text x="${L - 8}" y="${Y(p) + 4}" text-anchor="end">${p}</text>`;
    for (let d = 1; d <= span; d += step) g += `<text x="${X(d)}" y="${H - 8}" text-anchor="middle">${d}</text>`;
    g += `<path d="M${L} ${cut}H${W - R}" stroke="var(--ink)" stroke-dasharray="4 4"/>
      <path d="${line("p")}" fill="none" stroke="var(--bad)" stroke-width="2.5"/>
      <path d="${line("always_valid_p")}" fill="none" stroke="var(--ink)" stroke-width="4"/>`;
    const m = r.decision;
    if (m) g += `<path d="M${X(m.day)} ${T}V${H - B}" stroke="#1d6bff" stroke-width="2"/>`;
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.innerHTML = g;
  }
  function layers(r) {
    const mine = r.decision && r.decision.day < r.days.length + (r.done ? 1 : 0) ? 0 : r.days[r.days.length - 1].share;
    const row = (name, used) => {
      const own = r.scenario.layer === name ? mine / 100 : 0;
      return `<span style="font-size:14px">${name[0].toUpperCase() + name.slice(1)} layer</span><div class="lay">` +
        (used ? `<i style="width:${used}%;background:var(--ink);color:var(--bg)">Another test</i>` : "") +
        (own ? `<i style="width:${own}%;background:#b8f5d0;color:#0c0c0c">${own > 14 ? "This test" : ""}</i>` : "") + "</div>";
    };
    $("lays").innerHTML = `<b>Layers</b><p class="soft" style="font-size:14px">Tests in one layer never share a user.${r.done ? " This test has ended, so its traffic is free again." : ""}</p>` +
      row("paywall", 0) + row("checkout", 40);
  }
  const table = (el, head, rows) => {
    el.innerHTML = `<thead><tr>${head.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>` +
      rows.map((c) => `<tr>${c.map((v, i) => `<td data-l="${head[i]}" class="${v.c || ""}">${v.t ?? v}</td>`).join("")}</tr>`).join("") + "</tbody>";
  };
  function results(r) {
    const d = r.days[(r.decision?.day ?? r.days.length) - 1], rate = (a, i) => d.users[i] ? a[i] / d.users[i] : 0;
    table($("res"), ["Variant", "Users", "Bought", "Lift", "Errors"], r.names.map((n, i) => [
      n === "control" ? "Control" : n, fmt(d.users[i]), pct(rate(d.buyers, i)),
      i && rate(d.buyers, 0) ? signed(rate(d.buyers, i) / rate(d.buyers, 0) - 1) : "–", pct(rate(d.errors, i))]));
  }
  function history(r) {
    const h = r.decision ? r.history.filter((e) => e.at <= r.decision.day) : r.history;
    $("hist").innerHTML = h.map((e) => `<li><b>Day ${e.at}</b><span>${e.action[0].toUpperCase() + e.action.slice(1)}: ${e.detail}</span></li>`).join("");
  }
  function methods(r) {
    const cell = (m, truth) => {
      if (!m) return "Not reached";
      const ok = m.call === truth;
      const note = ok ? "right" : m.call === "no difference" ? "missed it" : truth === "no difference" ? "false alarm" : "wrong way";
      return { t: `${m.call[0].toUpperCase() + m.call.slice(1)}, ${note}`, c: ok ? "good" : "wrong" };
    };
    const none = (m) => m || (r.methods[0].planned ? { call: "no difference" } : null);
    const day = (m) => m?.day ? "Day " + m.day : "–";
    const list = [
      ["planned", "One look at the planned size", (m) => m], ["peek", "Ordinary test, checked daily", none],
      ["msprt", "mSPRT, checked daily", none], ["cuped", "CUPED, at the planned size", (m) => m],
      ["bayes", "Bayesian, at the planned size", (m) => m]];
    const many = r.methods.length > 1;
    const both = (m, raw, truth) => {
      const c = cell(m, truth);
      return c.t && raw?.day ? { ...c, t: `${c.t} (${day(raw).toLowerCase()})` } : c;
    };
    table($("meth"), many ? ["Method", ...r.methods.map((m) => m.arm)] : ["Method", "Called on", "Verdict"],
      list.map(([f, name, fix]) => many ? [name, ...r.methods.map((m) => both(fix(m[f]), m[f], m.truth))]
        : [name, day(r.methods[0][f]), cell(fix(r.methods[0][f]), r.methods[0].truth)]));
    const c = r.methods[0].cuped, b = r.methods[0].bayes, early = r.decision.day < r.days.length;
    $("mnote").textContent = (c ? `Here CUPED used past purchases to remove ${pct(c.variance_reduction, 0)} of the noise. The Bayesian chance that ${r.methods[0].arm} beats control is ${pct(b.chance_better, 1)}. `
      : "The test ended before its planned size, so three of the methods never got to report. ") +
      (early && c ? `The decision came on day ${r.decision.day}; later days show what would have happened if the test had kept running.` : "") +
      (many ? " With several variants, every method except the daily ordinary check uses a stricter cut-off." : "");
  }
  function frame(r) {
    const d = r.days[r.days.length - 1], k = r.scenario.arms.length;
    phase(r); chart(r); layers(r); results(r); history(r);
    $("pick").innerHTML = k > 1 ? r.scenario.arms.map((a, i) => `<button type="button" data-i="${i}" aria-pressed="${i === shown}">${a.name}</button>`).join("") : "";
    if (r.decision) {
      $("sday").textContent = `Day ${r.decision.day}`;
      $("sres").textContent = RESULT[r.decision.result] + (r.decision.winner || "");
      $("swhy").textContent = why(r);
    } else {
      $("sday").textContent = `Day ${d.day}`;
      $("sres").textContent = `${d.share / 100}% live`;
      $("swhy").textContent = `${fmt(Math.min(...d.users))} of ${fmt(r.planned_per_arm)} planned users in the smallest group.`;
    }
  }
  function go(instant) {
    let s;
    $("s-err").textContent = "";
    try { s = read(); } catch (e) {
      if (!Array.isArray(e)) throw e;
      $("s-err").textContent = e[1]; e[0].focus(); return;
    }
    const me = ++token, it = Sandbox.run(s);
    shown = 0; last = null;
    $("meth").innerHTML = ""; $("mnote").textContent = "The methods report when the test ends.";
    (function tick() {
      if (me !== token) return;
      const t0 = performance.now();
      let r;
      do { r = it.next().value; } while (instant && r && !r.done && performance.now() - t0 < 60);
      if (!r) return;
      last = r;
      if (r.done && r.decision.winner) shown = r.names.indexOf(r.decision.winner) - 1;
      frame(r);
      if (r.done) methods(r); else setTimeout(tick, instant ? 0 : Math.max(0, 260 - (performance.now() - t0)));
    })();
  }
  const mark = (b) => $("pre").querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", x === b));
  $("pre").innerHTML = PRESETS.map(([n], i) => `<button type="button" data-i="${i}" aria-pressed="${!i}">${n}</button>`).join("");
  $("pre").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    mark(b); load(PRESETS[b.dataset.i][1]); go(calm);
  });
  document.querySelector(".set").addEventListener("input", () => mark(null));
  $("addarm").addEventListener("click", () => { keep(); arms.push([0, 0]); drawArms(); mark(null); });
  $("arms").addEventListener("click", (e) => {
    const b = e.target.closest("[data-del]"); if (!b) return;
    keep(); arms.splice(+b.dataset.del, 1); drawArms(); mark(null);
  });
  $("s-run").addEventListener("click", () => go(calm));
  $("s-new").addEventListener("click", () => { seed++; go(calm); });
  $("pick").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b || !last) return;
    shown = +b.dataset.i; frame(last);
  });
  const ro2 = new ResizeObserver(() => last && chart(last)); ro2.observe($("pv"));
  load(PRESETS[0][1]); go(true);

  const S = window.SANDBOX_RESULTS;
  if (S) {
    const a = S.no_effect.called_a_difference, t = S.three_no_effect, bar = (n, s, q) =>
      `<div class="r"><span><b>${n}</b><small>${s}</small></span><span class="t ${q.ci95[0] > 0.05 ? "bad" : ""}"><i style="width:${q.rate * 100}%"></i></span><b>${pct(q.rate)}</b></div>`;
    $("rn").textContent = `${S.runs} of each`;
    $("rb").innerHTML = bar("Planned size", "one look", a.planned) + bar("Ordinary test", "checked daily", a.peek) +
      bar("mSPRT", "checked daily", a.msprt) + bar("CUPED", "planned size", a.cuped) + bar("Bayesian", "planned size", a.bayes) +
      bar("Three variants", "one look, no correction", t.uncorrected) + bar("Three variants", "one look, corrected", t.called_a_difference.planned);
    const p10 = S.lift_10.called_a_difference, big = S.lift_20, at5 = S.bad_launch.traffic_at_the_end["5.0"] || 0;
    $("rf").innerHTML = [
      [`${pct(p10.planned.rate, 0)} vs ${pct(p10.msprt.rate, 0)}`, `of real 10% lifts found: one look at the planned size, against mSPRT within the same time. Freedom to stop early costs some power. CUPED finds ${pct(p10.cuped.rate, 0)}.`],
      [`Day ${big.median_day_better.msprt} vs ${big.median_day_better.planned}`, "is when a 20% lift is typically called: mSPRT against waiting for the planned size."],
      [`${at5} of ${S.runs}`, `bad launches, with errors tripled, were rolled back while still at 5% of traffic. In total, ${S.bad_launch.results["rolled back"] || 0} were rolled back.`],
    ].map(([x, y]) => `<div><div class="big">${x}</div><p>${y}</p></div>`).join("");
  }
}
