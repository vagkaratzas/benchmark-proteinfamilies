// Hand-worked cases for metrics.js and the toy. Run: node docs/metrics.check.js
const assert = require("node:assert/strict");
require("./metrics.js");
require("./toy.js");
const { pairMetrics, topology, combine, scorecard } = globalThis.Metrics;
const range = (a, b) => new Set(Array.from({ length: b - a }, (_, i) => a + i));
const O = (family, a, b, db = "pfam") => ({ family, db, members: range(a, b) });
const G = (family, a, b) => ({ family, members: range(a, b) });

// 6 shared, 8 generated, 12 curated.
const m = pairMetrics(range(6, 14), range(0, 12));
assert.deepEqual([m.tp, m.precision, m.recall, m.jaccard], [6, 0.75, 0.5, 6 / 14]);
assert.ok(Math.abs(m.f1 - 0.6) < 1e-12);
assert.equal(pairMetrics(range(0, 3), range(5, 9)).f1, 0);

// One curated family in 4 pieces, and 4 curated families in one: same Jaccard, opposite topology.
const split = [
  [0, 3],
  [3, 6],
  [6, 9],
  [9, 12],
];
const s = topology(
  split.map(([a, b], i) => G("F" + i, a, b)),
  [O("A", 0, 12)],
);
const g = topology(
  [G("F", 0, 12)],
  split.map(([a, b], i) => O("O" + i, a, b)),
);
assert.deepEqual([s.nSplits, s.nMerges, g.nSplits, g.nMerges], [1, 0, 0, 1]);
assert.equal(pairMetrics(range(0, 3), range(0, 12)).jaccard, pairMetrics(range(0, 12), range(0, 3)).jaccard);

// The same proteins in two databases are redundancy, not a merge.
assert.equal(topology([G("F", 0, 10)], [O("A", 0, 6), O("B", 6, 10, "panther")]).nMerges, 0);
assert.equal(topology([G("F", 0, 10)], [O("A", 0, 6), O("B", 6, 10)]).nMerges, 1);

// Identical copies cost no F1, but show as overlap. They bring nothing new, so they are no split.
const copies = scorecard([G("F1", 0, 10), G("F2", 0, 10), G("F3", 0, 10)], [O("A", 0, 10)], new Set());
assert.deepEqual(
  [copies.components.mean_f1, copies.topo.nSplits, copies.topo.overlapPairs, copies.topo.multiFamilyFraction],
  [1, 0, 3, 1],
);

// 10 curated + 2 decoys recruited out of 20 curated in two families; B is lost.
const c = scorecard([G("F1", 0, 10), G("F2", 20, 22)], [O("A", 0, 10), O("B", 10, 20)], range(20, 30));
assert.deepEqual(Object.values(c.components), [1, 0.5, 0.5, 1 - 2 / 12, 1]);
assert.deepEqual([c.topo.nOneToOne, c.topo.vanished.length, c.topo.nSpurious], [1, 1, 1]);
assert.equal(scorecard([], [O("A", 0, 10)], new Set()).components.family_coverage, 0);

assert.ok(Math.abs(c.composite - (1 + 0.5 + 0.5 + 10 / 12 + 1) / 5) < 1e-12);
assert.equal(
  combine(c.components, {
    mean_f1: 1,
    family_coverage: 3,
    sequence_coverage: 0,
    no_decoy_recruitment: 0,
    no_split_merge: 0,
  }),
  0.625,
);

// The toy: same seed, same universe; decoys keep their distance.
const { makeUniverse } = globalThis.Toy;
for (let seed = 1; seed <= 50; seed++) {
  const u = makeUniverse(seed);
  assert.deepEqual(u.points, makeUniverse(seed).points);
  assert.equal(u.originals.length, 10);
  for (const d of u.decoys)
    u.points.forEach(
      (p, i) =>
        i === d || assert.ok(Math.hypot(p.x - u.points[d].x, p.y - u.points[d].y) >= (u.decoys.has(i) ? 2.6 : 4)),
    );
}
console.log("metrics.check.js: all checks passed");
