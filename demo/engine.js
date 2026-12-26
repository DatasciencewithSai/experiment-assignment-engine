// The Python engine's hashing and assignment, for the browser demo.
// tests/js_parity.test.mjs checks it against the same frozen vectors as the Python code.
(function (root) {
  const enc = new TextEncoder();
  const K = [], H0 = [];
  for (let n = 2; K.length < 64; n++) {
    let prime = true;
    for (let d = 2; d * d <= n; d++) if (n % d === 0) { prime = false; break; }
    if (!prime) continue;
    const frac = (x) => ((x - Math.floor(x)) * 4294967296) | 0;
    if (H0.length < 8) H0.push(frac(Math.sqrt(n)));
    K.push(frac(Math.cbrt(n)));
  }
  const W = new Int32Array(64);
  function sha256Words(text) {
    const src = enc.encode(text), blocks = ((src.length + 8) >> 6) + 1;
    const data = new Uint8Array(blocks * 64);
    data.set(src);
    data[src.length] = 0x80;
    const view = new DataView(data.buffer);
    view.setUint32(data.length - 4, src.length * 8);
    const s = H0.slice();
    for (let off = 0; off < data.length; off += 64) {
      for (let i = 0; i < 16; i++) W[i] = view.getInt32(off + i * 4);
      for (let i = 16; i < 64; i++) {
        const a = W[i - 15], b = W[i - 2];
        const s0 = ((a >>> 7) | (a << 25)) ^ ((a >>> 18) | (a << 14)) ^ (a >>> 3);
        const s1 = ((b >>> 17) | (b << 15)) ^ ((b >>> 19) | (b << 13)) ^ (b >>> 10);
        W[i] = (W[i - 16] + s0 + W[i - 7] + s1) | 0;
      }
      let [a, b, c, d, e, f, g, h] = s;
      for (let i = 0; i < 64; i++) {
        const S1 = ((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7));
        const t1 = (h + S1 + ((e & f) ^ (~e & g)) + K[i] + W[i]) | 0;
        const S0 = ((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10));
        const t2 = (S0 + ((a & b) ^ (a & c) ^ (b & c))) | 0;
        h = g; g = f; f = e; e = (d + t1) | 0; d = c; c = b; b = a; a = (t1 + t2) | 0;
      }
      [a, b, c, d, e, f, g, h].forEach((v, i) => { s[i] = (s[i] + v) | 0; });
    }
    return s;
  }
  const hex = (w) => (w >>> 0).toString(16).padStart(8, "0");
  const sha256Hex = (text) => sha256Words(text).map(hex).join("");
  // First 60 bits mod 10,000, split so every step stays an exact double.
  function sha256Bucket(text) {
    const w = sha256Words(text);
    return (((w[0] >>> 0) % 10000) * (268435456 % 10000) + (w[1] >>> 4)) % 10000;
  }
  function fnv1a(text) {
    let h = 0x811c9dc5;
    for (const b of enc.encode(text)) h = Math.imul(h ^ b, 0x01000193);
    return h >>> 0;
  }
  const HASHERS = {
    sha256: (salt, id) => sha256Bucket(salt + ":" + id),
    fnv1a: (salt, id) => fnv1a(salt + ":" + id) % 10000,
    // User id first, salt last, 1,000 buckets
    fnv_last: (salt, id) => (fnv1a(id + salt) % 1000) * 10,
  };
  const bucket = (salt, id, hasher = "sha256") => HASHERS[hasher](salt, id);
  function assign(exp, id) {
    const layerBucket = bucket("layer." + exp.layer, id);
    const inTraffic = exp.slots.some(([a, b]) => layerBucket >= a && layerBucket < b);
    if (!inTraffic) return { variant: null, layerBucket, variantBucket: null };
    const variantBucket = bucket(exp.salt || "exp." + exp.key, id);
    let upper = 0;
    for (const [name, w] of Object.entries(exp.variants))
      if (variantBucket < (upper += w)) return { variant: name, layerBucket, variantBucket };
  }
  // Upper tail of chi-square with 1 degree of freedom
  function chi1(x) {
    const z = Math.sqrt(Math.max(0, x) / 2), t = 1 / (1 + 0.5 * z);
    return t * Math.exp(-z * z - 1.26551223 + t * (1.00002368 + t * (0.37409196 + t * (0.09678418 +
      t * (-0.18628806 + t * (0.27886807 + t * (-1.13520398 + t * (1.48851587 +
      t * (-0.82215223 + t * 0.17087277)))))))));
  }
  function srm(a, b) { return a + b ? chi1((a - b) ** 2 / (a + b)) : 1; }
  // Independence of two experiments, from counts [[a, b], [c, d]]
  function indep([[a, b], [c, d]]) {
    const den = (a + b) * (c + d) * (a + c) * (b + d);
    return den ? chi1((a + b + c + d) * (a * d - b * c) ** 2 / den) : 1;
  }
  // Users per arm to detect `lift` (relative) at 5% significance and 80% power, as in abtest
  function sampleSize(base, lift) {
    const p2 = base * (1 + lift), m = (base + p2) / 2;
    const s = 1.959963984540054 * Math.sqrt(2 * m * (1 - m)) +
      0.8416212335729143 * Math.sqrt(base * (1 - base) + p2 * (1 - p2));
    return Math.ceil(s * s / (p2 - base) ** 2);
  }
  // One conversion metric, 50/50 split: the same rules as assignment/analysis.py
  function readout({ n, x, planned }) {
    const [a, b] = [x[0] / n[0], x[1] / n[1]], diff = b - a, srmP = srm(n[0], n[1]);
    const se = Math.sqrt(a * (1 - a) / n[0] + b * (1 - b) / n[1]);
    const p = chi1((diff / se) ** 2), half = 1.959963984540054 * se;
    const decision = srmP < 0.0005 ? "invalid" : Math.min(...n) < planned ? "keep running"
      : p >= 0.05 ? "inconclusive" : diff > 0 ? "ship" : "don't ship";
    return { rates: [a, b], diff, low: diff - half, high: diff + half, p, srmP, decision };
  }
  root.Assign = { words: sha256Words, sha256Hex, fnv1a, bucket, assign, srm, indep, chi1, sampleSize, readout };
})(typeof window === "undefined" ? globalThis : window);
