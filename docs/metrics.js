// The definitions of bin/calculate_family_metrics.py, analyze_splits_merges.py and
// compute_scorecard.py, on plain Sets. A family is { family, db, members: Set }.
// Check with: node docs/metrics.check.js
(function (root) {
  "use strict";

  const shared = (a, b) => {
    let n = 0;
    for (const x of a) if (b.has(x)) n++;
    return n;
  };

  function pairMetrics(g, o) {
    const tp = shared(g, o);
    const precision = g.size ? tp / g.size : 0;
    const recall = o.size ? tp / o.size : 0;
    const union = g.size + o.size - tp;
    return {
      tp,
      precision,
      recall,
      f1: precision + recall ? (2 * precision * recall) / (precision + recall) : 0,
      jaccard: union ? tp / union : 0,
    };
  }

  // Best F1 of each matched curated family, with the pair that gave it.
  function bestMatches(generated, originals) {
    const best = new Map();
    for (const o of originals)
      for (const g of generated) {
        const m = pairMetrics(g.members, o.members);
        const key = o.db + "/" + o.family;
        if (m.tp && (!best.has(key) || m.f1 > best.get(key).f1)) best.set(key, { ...m, generated: g, original: o });
      }
    return best;
  }

  // Edges that bring at least one member that no other edge of the group brings.
  function contributors(edges, otherSide, sharedSide) {
    return edges.filter((edge) =>
      [...edge.inter].some(
        (x) => !edges.some((e) => e !== edge && e[otherSide].members.has(x) && edge[sharedSide].members.has(x)),
      ),
    );
  }

  const groupBy = (items, key) => {
    const groups = new Map();
    for (const item of items) {
      const k = key(item);
      if (!groups.has(k)) groups.set(k, []);
      groups.get(k).push(item);
    }
    return groups;
  };

  function topology(generated, originals, { association = 0.1, minShared = 3, overlap = 0.5 } = {}) {
    const edges = [];
    for (const g of generated)
      for (const o of originals) {
        const inter = new Set([...g.members].filter((x) => o.members.has(x)));
        if (inter.size < minShared) continue;
        const split = inter.size / g.members.size >= association;
        const merge = inter.size / o.members.size >= association;
        if (split || merge) edges.push({ g, o, inter, split, merge });
      }
    const oKey = (o) => o.db + "/" + o.family;

    const splits = [];
    for (const group of groupBy(
      edges.filter((e) => e.split),
      (e) => oKey(e.o),
    ).values()) {
      const c = contributors(group, "g", "o");
      if (c.length >= 2) splits.push(c);
    }
    const merges = [];
    for (const group of groupBy(
      edges.filter((e) => e.merge),
      (e) => e.g.family + "\t" + e.o.db,
    ).values()) {
      const c = contributors(group, "o", "g");
      if (c.length >= 2) merges.push(c);
    }

    const oneToOne = [];
    for (const layer of groupBy(edges, (e) => e.o.db).values()) {
      const byO = groupBy(layer, (e) => e.o.family);
      const byG = groupBy(layer, (e) => e.g.family);
      for (const e of layer) if (byO.get(e.o.family).length === 1 && byG.get(e.g.family).length === 1) oneToOne.push(e);
    }
    const seenO = new Set(edges.map((e) => oKey(e.o)));
    const seenG = new Set(edges.map((e) => e.g.family));

    let overlapPairs = 0;
    for (let i = 0; i < generated.length; i++)
      for (let j = i + 1; j < generated.length; j++) {
        const m = pairMetrics(generated[i].members, generated[j].members);
        if (m.tp && m.jaccard >= overlap) overlapPairs++;
      }
    const times = new Map();
    for (const g of generated) for (const x of g.members) times.set(x, (times.get(x) || 0) + 1);
    const multi = [...times.values()].filter((n) => n > 1).length;

    return {
      splits,
      merges,
      oneToOne,
      nSplits: splits.length,
      nMerges: merges.length,
      nOneToOne: oneToOne.length,
      vanished: originals.filter((o) => !seenO.has(oKey(o))),
      nSpurious: generated.filter((g) => !seenG.has(g.family)).length,
      overlapPairs,
      multiFamilyFraction: times.size ? multi / times.size : 0,
    };
  }

  const COMPONENTS = ["mean_f1", "family_coverage", "sequence_coverage", "no_decoy_recruitment", "no_split_merge"];

  function combine(components, weights = {}) {
    const total = COMPONENTS.reduce((s, c) => s + (weights[c] ?? 1), 0);
    return total ? COMPONENTS.reduce((s, c) => s + components[c] * (weights[c] ?? 1), 0) / total : 0;
  }

  function scorecard(generated, originals, decoys) {
    const best = bestMatches(generated, originals);
    const topo = topology(generated, originals);
    const recruited = new Set(generated.flatMap((g) => [...g.members]));
    const curated = new Set(originals.flatMap((o) => [...o.members]));
    const matched = [...best.values()];
    const mean = (key) => (matched.length ? matched.reduce((s, m) => s + m[key], 0) / matched.length : 0);
    const decoyRate = recruited.size ? shared(recruited, decoys) / recruited.size : 0;
    const events = topo.nSplits + topo.nMerges;
    const denominator = topo.nOneToOne + events + topo.vanished.length + topo.nSpurious;
    const components = {
      mean_f1: mean("f1"),
      family_coverage: originals.length ? matched.length / originals.length : 0,
      sequence_coverage: curated.size ? shared(curated, recruited) / curated.size : 0,
      no_decoy_recruitment: 1 - decoyRate,
      no_split_merge: 1 - (denominator ? events / denominator : 0),
    };
    return {
      components,
      composite: combine(components),
      best,
      topo,
      precision: mean("precision"),
      recall: mean("recall"),
      nDecoys: shared(recruited, decoys),
      nRecruited: recruited.size,
      decoyRate,
    };
  }

  root.Metrics = { COMPONENTS, pairMetrics, bestMatches, topology, combine, scorecard };
})(globalThis);
