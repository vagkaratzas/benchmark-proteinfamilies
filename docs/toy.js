// The toy world: proteins are points on a flat map, near = alike. Nothing here is the pipeline.
(function (root) {
  "use strict";
  const W = 100;
  const H = 66;

  function rng(seed) {
    let a = seed >>> 0;
    return () => {
      a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  const dist = (p, q) => Math.hypot(p.x - q.x, p.y - q.y);

  // Curated families of different size, spread and shape, then decoys away from all of them.
  function makeUniverse(seed, { families = 10, decoys = 60 } = {}) {
    const rand = rng(seed);
    const normal = () => Math.sqrt(-2 * Math.log(1 - rand())) * Math.cos(2 * Math.PI * rand());
    const inside = (p) => p.x > 2 && p.x < W - 2 && p.y > 2 && p.y < H - 2;
    const points = [];
    const originals = [];
    const centres = [];
    for (let tries = 0; originals.length < families && tries < 4000; tries++) {
      const c = { x: 9 + rand() * (W - 18), y: 9 + rand() * (H - 18) };
      if (centres.some((d) => dist(c, d) < 11.5)) continue;
      centres.push(c);
      const size = Math.round(8 + 20 * rand() ** 1.6);
      const spread = 1.1 + 2 * rand();
      const lobes = rand() < 0.4 ? 3.2 + 2.2 * rand() : 0;
      const angle = rand() * Math.PI;
      const members = new Set();
      while (members.size < size) {
        const side = members.size % 2 ? lobes : -lobes;
        const p = {
          x: c.x + side * Math.cos(angle) + normal() * spread,
          y: c.y + side * Math.sin(angle) + normal() * spread,
        };
        if (!inside(p) || dist(p, c) > lobes + 2.4 * spread) continue;
        members.add(points.length);
        points.push(p);
      }
      originals.push({ family: String.fromCharCode(65 + originals.length), db: "toy", members, centre: c });
    }
    const decoySet = new Set();
    for (let tries = 0; decoySet.size < decoys && tries < 9000; tries++) {
      const p = { x: 2 + rand() * (W - 4), y: 2 + rand() * (H - 4) };
      if (points.some((q, i) => dist(p, q) < (decoySet.has(i) ? 2.6 : 4))) continue;
      decoySet.add(points.length);
      points.push(p);
    }
    return { seed, points, originals, decoys: decoySet };
  }

  // The toy family builder: cluster, drop small clusters, recruit around each centre, join overlapping families.
  function build(universe, { radius, minSize, reach, join }) {
    const { points } = universe;
    const free = new Set(points.keys());
    const near = points.map((p) => {
      const list = [];
      for (let j = 0; j < points.length; j++) if (dist(p, points[j]) <= radius) list.push(j);
      return list;
    });
    let families = [];
    for (;;) {
      let best = [];
      for (const i of free) {
        const group = near[i].filter((j) => free.has(j));
        if (group.length > best.length) best = group;
      }
      if (best.length < Math.max(minSize, 1)) break;
      best.forEach((j) => free.delete(j));
      const c = {
        x: best.reduce((s, j) => s + points[j].x, 0) / best.length,
        y: best.reduce((s, j) => s + points[j].y, 0) / best.length,
      };
      const members = new Set(best);
      points.forEach((p, j) => dist(p, c) <= reach && members.add(j));
      families.push(members);
    }
    for (let joined = true; joined && join <= 1; ) {
      joined = false;
      outer: for (let i = 0; i < families.length; i++)
        for (let j = i + 1; j < families.length; j++) {
          const both = [...families[i]].filter((x) => families[j].has(x)).length;
          if (both / Math.min(families[i].size, families[j].size) >= join) {
            families[i] = new Set([...families[i], ...families[j]]);
            families.splice(j, 1);
            joined = true;
            break outer;
          }
        }
    }
    return families.map((members, i) => ({ family: "F" + (i + 1), members }));
  }

  // A different toy tool: any two proteins closer than `step` end up in one family.
  function chain(universe, { step, minSize }) {
    const { points } = universe;
    const free = new Set(points.keys());
    const families = [];
    while (free.size) {
      const queue = [free.values().next().value];
      free.delete(queue[0]);
      for (let k = 0; k < queue.length; k++)
        for (const j of [...free])
          if (dist(points[queue[k]], points[j]) <= step) {
            free.delete(j);
            queue.push(j);
          }
      if (queue.length >= minSize) families.push(new Set(queue));
    }
    return families.map((members, i) => ({ family: "F" + (i + 1), members }));
  }

  // Shortest set of lines that connects a family, to draw it like a constellation.
  function tree(points, members) {
    const left = [...members];
    if (!left.length) return [];
    const done = [left.pop()];
    const lines = [];
    while (left.length) {
      let best = [Infinity];
      for (const a of done)
        for (let k = 0; k < left.length; k++) {
          const d = dist(points[a], points[left[k]]);
          if (d < best[0]) best = [d, a, k];
        }
      const b = left.splice(best[2], 1)[0];
      lines.push([best[1], b]);
      done.push(b);
    }
    return lines;
  }

  // Search the two main knobs from outside: each round tries settings in a box around the best so far,
  // and the box halves every round. Yields one trial at a time, so the page can draw it.
  const LIMITS = { radius: [1.5, 9], reach: [1.5, 14] };
  function* search(score, seed, rounds = 6, perRound = 6) {
    const rand = rng(seed);
    let best = null;
    for (let round = 0; round < rounds; round++) {
      const box = {};
      for (const knob in LIMITS) {
        const [lo, hi] = LIMITS[knob];
        const half = (hi - lo) / 2 ** (round + 1);
        box[knob] = best ? [Math.max(lo, best[knob] - half), Math.min(hi, best[knob] + half)] : [lo, hi];
      }
      for (let k = 0; k < perRound; k++) {
        const pick = ([lo, hi]) => Math.round((lo + rand() * (hi - lo)) * 2) / 2;
        const trial = { round, box, radius: pick(box.radius), reach: pick(box.reach) };
        trial.score = score(trial);
        if (!best || trial.score > best.score) best = trial;
        yield { trial, best };
      }
    }
  }

  root.Toy = { W, H, rng, makeUniverse, build, chain, tree, search, LIMITS };
})(globalThis);
