(function () {
  "use strict";
  const { COMPONENTS, pairMetrics, topology, combine, scorecard } = globalThis.Metrics;
  const { W, H, rng, makeUniverse, build, chain, tree, search, LIMITS } = globalThis.Toy;
  const $ = (id) => document.getElementById(id);
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  const f2 = (x) => x.toFixed(2);
  const f3 = (x) => x.toFixed(3);
  const mean = (a) => a.reduce((s, x) => s + x, 0) / a.length;
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  const table = (head, body) =>
    `<thead><tr>${head.map((h) => `<th scope="col">${h}</th>`).join("")}</tr></thead><tbody>` +
    body
      .map(([name, ...cells]) => `<tr><th scope="row">${name}</th>${cells.map((c) => `<td>${c}</td>`).join("")}</tr>`)
      .join("") +
    "</tbody>";
  const newSeed = () => 1 + Math.floor(Math.random() * 99999);
  const LABELS = {
    mean_f1: ["Match quality", "mean best F1 of the families found"],
    family_coverage: ["Families found", "curated families that share a protein with a tool family"],
    sequence_coverage: ["Proteins found", "curated proteins in any tool family"],
    no_decoy_recruitment: ["Free of decoys", "1 minus the share of decoys among recruited proteins"],
    no_split_merge: ["Free of splits and merges", "1 minus the share of split and merge events"],
  };

  /* ---------- the sky: one universe and the families of a tool ---------- */

  function sky(svg, u, families, { truth = true, blind = false, decoys = true, answer = true, wires = true } = {}) {
    const recruited = new Set(families.flatMap((g) => [...g.members]));
    const at = (i) => u.points[i];
    const n = (x) => x.toFixed(1);
    let out = "";
    if (truth)
      for (const o of u.originals) {
        out += `<g class="cloud">${[...o.members].map((i) => `<circle cx="${n(at(i).x)}" cy="${n(at(i).y)}" r="2.9"/>`).join("")}</g>`;
      }
    if (wires)
      families.forEach((g, k) => {
        const d = tree(u.points, g.members).map(([a, b]) => `M${n(at(a).x)} ${n(at(a).y)}L${n(at(b).x)} ${n(at(b).y)}`);
        out += `<path class="wire" style="animation-delay:${k * 60}ms" d="${d.join("")}"><title>${g.family}: ${g.members.size} proteins</title></path>`;
      });
    u.points.forEach((p, i) => {
      const decoy = u.decoys.has(i);
      if (decoy && !decoys) return;
      const x = n(p.x);
      const y = n(p.y);
      if (blind) out += `<circle class="p-blind" cx="${x}" cy="${y}" r="0.85"/>`;
      else if (decoy) {
        const on = answer && recruited.has(i);
        out += `<path class="${on ? "d-in" : "d-out"}" d="M${x} ${n(p.y - 1.25)}l1.25 1.25-1.25 1.25-1.25-1.25Z"/>`;
      } else out += `<circle class="${!answer || recruited.has(i) ? "p-in" : "p-out"}" cx="${x}" cy="${y}" r="0.85"/>`;
    });
    if (truth)
      for (const o of u.originals) {
        const top = Math.min(...[...o.members].map((i) => at(i).y));
        out += `<text x="${n(o.centre.x)}" y="${n(Math.max(3.4, top - 1.8))}">${o.family}</text>`;
      }
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.innerHTML = out;
  }

  const KNOBS = { radius: 4.5, reach: 6, minSize: 4, join: 50 };
  const buildWith = (u, k) => build(u, { ...k, join: k.join > 100 ? 2 : k.join / 100 });
  const score = (u, families) => scorecard(families, u.originals, u.decoys);

  /* ---------- the story ---------- */

  const storyUniverse = makeUniverse(7);
  const storyFamilies = buildWith(storyUniverse, KNOBS);
  const storyScore = score(storyUniverse, storyFamilies);
  const STORY = [
    [
      "Take families that people curated",
      "Each cloud is one curated family, A to J. Its points are the member proteins. This is the answer key.",
      { decoys: false, wires: false, answer: false },
    ],
    [
      "Add decoys",
      "The diamonds are proteins that belong to none of these families. A careful tool leaves them alone.",
      { wires: false, answer: false },
    ],
    [
      "Hide the answer",
      "Mix everything and give each protein a neutral name. This is all that the tool gets to see. The first three steps are PRE.",
      { truth: false, blind: true, wires: false },
    ],
    [
      "Let a tool build families",
      "You run the tool. It joins the proteins that look alike to it. Each group of lines is one family.",
      { truth: false, blind: true },
    ],
    [
      "Uncover the answer and score",
      `POST lays the tool's families over the curated ones. Here ${storyScore.best.size} of ${storyUniverse.originals.length} curated families were found, with a mean best F1 of ${f2(storyScore.components.mean_f1)}. ` +
        `The tool made ${plural(storyScore.topo.nSplits, "split", "splits")} and ${plural(storyScore.topo.nMerges, "merge", "merges")}, and took in ${plural(storyScore.nDecoys, "decoy", "decoys")} (filled diamonds). Hollow points are proteins it missed.`,
      {},
    ],
  ];
  let step = 0;
  let storyTimer = null;
  function showStep(k, say = true) {
    step = k;
    const [title, body, options] = STORY[k];
    $("story-no").textContent = `Step ${k + 1} of ${STORY.length}`;
    $("story-title").textContent = title;
    $("story-body").textContent = body;
    if (say) $("story-live").textContent = `Step ${k + 1}: ${title}. ${body}`;
    $("story-back").disabled = k === 0;
    $("story-next").textContent = k === STORY.length - 1 ? "Start again" : "Next step";
    sky($("story-sky"), storyUniverse, storyFamilies, options);
  }
  function stopStory() {
    clearInterval(storyTimer);
    storyTimer = null;
    $("story-play").textContent = "Play all";
  }
  $("story-next").onclick = () => (stopStory(), showStep((step + 1) % STORY.length));
  $("story-back").onclick = () => (stopStory(), showStep(Math.max(0, step - 1)));
  $("story-play").onclick = () => {
    if (storyTimer) return stopStory();
    $("story-play").textContent = "Pause";
    showStep(step === STORY.length - 1 ? 0 : step + 1);
    storyTimer = setInterval(() => (step === STORY.length - 1 ? stopStory() : showStep(step + 1)), 4500);
  };
  showStep(0, false);

  /* ---------- the lab ---------- */

  let labUniverse = makeUniverse(42);
  const knobs = () => Object.fromEntries(Object.keys(KNOBS).map((k) => [k, +$("k-" + k).value]));
  const meter = (v) => `<span class="meter" aria-hidden="true"><i style="width:${(v * 100).toFixed(1)}%"></i></span>`;

  function drawLab() {
    const k = knobs();
    $("o-radius").textContent = k.radius;
    $("o-reach").textContent = k.reach;
    $("o-minSize").textContent = plural(k.minSize, "protein", "proteins");
    $("o-join").textContent = k.join > 100 ? "never" : `at ${k.join}%`;
    const families = buildWith(labUniverse, k);
    const s = score(labUniverse, families);
    sky($("lab-sky"), labUniverse, families);
    $("lab-seed").textContent =
      `Universe drawn with seed ${labUniverse.seed}: ${labUniverse.points.length} proteins, ${labUniverse.originals.length} curated families, ${labUniverse.decoys.size} decoys.`;
    const t = s.topo;
    $("lab-score").innerHTML =
      `<div class="score"><div class="total"><b>${f3(s.composite)}</b><span>combined score (exploratory)</span></div><dl>` +
      COMPONENTS.map(
        (c) =>
          `<div><dt>${LABELS[c][0]}<small>${LABELS[c][1]}</small></dt><dd>${meter(s.components[c])}<b>${f2(s.components[c])}</b></dd></div>`,
      ).join("") +
      "</dl></div>";
    $("lab-counts").textContent =
      `The tool made ${plural(families.length, "family", "families")}: ` +
      [
        plural(t.nOneToOne, "one-to-one match", "one-to-one matches"),
        plural(t.nSplits, "split", "splits"),
        plural(t.nMerges, "merge", "merges"),
        plural(t.vanished.length, "curated family lost", "curated families lost"),
        plural(t.nSpurious, "family with no curated partner", "families with no curated partner"),
        `${plural(s.nDecoys, "decoy", "decoys")} among ${s.nRecruited} recruited proteins`,
      ].join(", ") +
      `. Mean precision ${f2(s.precision)}, mean recall ${f2(s.recall)}.`;

    const splitOf = new Set(t.splits.map((c) => c[0].o.family));
    const mergedOf = new Set(t.merges.flatMap((c) => c.map((e) => e.o.family)));
    const lost = new Set(t.vanished.map((o) => o.family));
    const alone = new Set(t.oneToOne.map((e) => e.o.family));
    $("lab-table").innerHTML =
      `<thead><tr>${["Curated family", "Size", "Best tool family", "Precision", "Recall", "F1", "Jaccard", "Outcome"].map((h) => `<th scope="col">${h}</th>`).join("")}</tr></thead><tbody>` +
      labUniverse.originals
        .map((o) => {
          const b = s.best.get("toy/" + o.family);
          const outcome = lost.has(o.family)
            ? "lost"
            : [
                splitOf.has(o.family) && "split",
                mergedOf.has(o.family) && "merged with another",
                alone.has(o.family) && "one to one",
              ]
                .filter(Boolean)
                .join(", ") || "overlaps several";
          return `<tr><th scope="row">${o.family}</th><td>${o.members.size}</td>${b ? `<td>${b.generated.family} (${b.generated.members.size})</td><td>${f2(b.precision)}</td><td>${f2(b.recall)}</td><td>${f2(b.f1)}</td><td>${f2(b.jaccard)}</td>` : "<td>none</td><td></td><td></td><td></td><td></td>"}<td>${outcome}</td></tr>`;
        })
        .join("") +
      "</tbody>";
  }
  $("knobs").addEventListener("input", drawLab);
  $("lab-new").onclick = () => {
    labUniverse = makeUniverse(newSeed());
    drawLab();
  };
  $("lab-reset").onclick = () => {
    for (const k in KNOBS) $("k-" + k).value = KNOBS[k];
    drawLab();
  };
  drawLab();

  /* ---------- PRE: the tree rule of bin/sample_interpro.py ---------- */

  // [entry, parent, label]
  const TREE = [
    [0, null, "Kinase-like"],
    [1, 0, "Protein kinase"],
    [2, 1, "Ser/Thr kinase"],
    [3, 1, "Tyr kinase"],
    [4, 0, "Lipid kinase"],
    [5, null, "Globin-like"],
    [6, 5, "Haemoglobin"],
    [7, 5, "Myoglobin"],
    [8, null, "Protease"],
    [9, 8, "Serine protease"],
    [10, 9, "Trypsin type"],
    [11, 8, "Metalloprotease"],
  ];
  const kids = (id) => TREE.filter((e) => e[1] === id).map((e) => e[0]);
  const below = (id) => kids(id).flatMap((k) => [k, ...below(k)]);
  const above = (id) => (TREE[id][1] === null ? [] : [TREE[id][1], ...above(TREE[id][1])]);
  const beside = (id) => (TREE[id][1] === null ? [] : kids(TREE[id][1]).filter((k) => k !== id));
  const relatives = (id) => [...below(id), ...above(id), ...beside(id)];
  let drawn = [];

  const treeNode = (id) =>
    `<li><button type="button" data-id="${id}">${TREE[id][2]}<span></span></button>${kids(id).length ? `<ul>${kids(id).map(treeNode).join("")}</ul>` : ""}</li>`;
  $("tree").innerHTML = `<ul>${TREE.filter((e) => e[1] === null)
    .map((e) => treeNode(e[0]))
    .join("")}</ul>`;
  function drawTree() {
    const blocked = new Set(drawn.flatMap(relatives));
    for (const b of $("tree").querySelectorAll("button")) {
      const id = +b.dataset.id;
      const state = drawn.includes(id) ? "drawn" : blocked.has(id) ? "blocked" : "";
      b.className = state;
      b.setAttribute("aria-disabled", String(state !== ""));
      b.lastChild.textContent = state;
    }
    const left = TREE.length - drawn.length - blocked.size;
    $("tree-status").textContent = `${drawn.length} drawn, ${blocked.size} blocked as relatives, ${left} still free.`;
  }
  const isFree = (id) => !drawn.includes(id) && !drawn.some((d) => relatives(d).includes(id));
  $("tree").onclick = (e) => {
    const b = e.target.closest("button");
    if (!b || !isFree(+b.dataset.id)) return;
    drawn.push(+b.dataset.id);
    drawTree();
  };
  $("tree-random").onclick = () => {
    drawn = [];
    for (;;) {
      const free = TREE.map((e) => e[0]).filter(isFree);
      if (!free.length) break;
      drawn.push(free[Math.floor(Math.random() * free.length)]);
    }
    drawTree();
  };
  $("tree-clear").onclick = () => {
    drawn = [];
    drawTree();
  };
  drawn = [2];
  drawTree();

  /* ---------- POST: small figures ---------- */

  const range = (a, b) => new Set(Array.from({ length: b - a }, (_, i) => a + i));
  // One row per family over the same proteins 0..n-1; a filled dot is a member.
  const rows = (list, n) =>
    `<div class="rows" role="img" aria-label="${list.map((r) => `${r.name}: ${r.members.size} proteins`).join("; ")}">` +
    list
      .map(
        (r) =>
          `<span class="${r.kind}"><em>${r.name}</em><i>${Array.from({ length: n }, (_, i) => `<b class="${r.members.has(i) ? "on" : ""}"></b>`).join("")}</i></span>`,
      )
      .join("") +
    "</div>";
  const nums = (pairs) => pairs.map(([k, v]) => `<span><b>${v}</b>${k}</span>`).join("");

  function drawMatch() {
    const found = +$("k-shared").value;
    const extra = +$("k-extra").value;
    $("o-shared").textContent = `${found} of 12`;
    $("o-extra").textContent = extra;
    const curated = range(0, 12);
    const made = range(12 - found, 12 + extra);
    const m = pairMetrics(made, curated);
    $("match-dots").innerHTML = rows(
      [
        { name: "Curated", kind: "cur", members: curated },
        { name: "Tool", kind: "gen", members: made },
      ],
      20,
    );
    $("match-nums").innerHTML = m.tp
      ? nums([
          ["precision", f2(m.precision)],
          ["recall", f2(m.recall)],
          ["F1", f2(m.f1)],
          ["Jaccard", f2(m.jaccard)],
        ])
      : "<p>No shared protein, so POST does not list this pair as a match.</p>";
  }
  $("k-shared").oninput = $("k-extra").oninput = drawMatch;
  drawMatch();

  function drawSplit() {
    const n = +$("k-pieces").value;
    $("o-pieces").textContent = n;
    const whole = range(0, 12);
    const parts = Array.from({ length: n }, (_, i) => range((i * 12) / n, ((i + 1) * 12) / n));
    const row = (kind, name) => (members, i) => ({ kind, name: parts.length > 1 ? `${name} ${i + 1}` : name, members });
    $("split-dots").innerHTML =
      `<p class="small">One curated family, ${plural(n, "tool family", "tool families")}</p>` +
      rows([{ name: "Curated", kind: "cur", members: whole }, ...parts.map(row("gen", "Tool"))], 12) +
      `<p class="small">${plural(n, "curated family", "curated families")}, one tool family</p>` +
      rows([...parts.map(row("cur", "Curated")), { name: "Tool", kind: "gen", members: whole }], 12);
    const whole1 = [{ family: "W", db: "toy", members: whole }];
    const parts1 = parts.map((members, i) => ({ family: "P" + i, db: "toy", members }));
    const cell = (generated, originals) => {
      const m = pairMetrics(generated[0].members, originals[0].members);
      const t = topology(generated, originals);
      return (
        [m.jaccard, m.precision, m.recall].map((x) => `<td>${f2(x)}</td>`).join("") +
        `<td>${t.nSplits}</td><td>${t.nMerges}</td>`
      );
    };
    $("split-table").innerHTML =
      `<thead><tr><td></td>${["Jaccard", "Precision", "Recall", "Splits", "Merges"].map((h) => `<th scope="col">${h}</th>`).join("")}</tr></thead>` +
      `<tbody><tr><th scope="row">In pieces</th>${cell(parts1, whole1)}</tr><tr><th scope="row">Lumped</th>${cell(whole1, parts1)}</tr></tbody>`;
  }
  $("k-pieces").oninput = drawSplit;
  drawSplit();

  function drawDb() {
    const all = document.querySelector("input[name=layer]:checked").value === "all";
    const pfam = { family: "Pfam", db: "pfam", members: range(0, 9) };
    const panther = { family: "PANTHER", db: all ? "pfam" : "panther", members: range(3, 12) };
    const tool = { family: "Tool", members: range(0, 12) };
    $("db-dots").innerHTML = rows(
      [
        { name: "Pfam", kind: "cur", members: pfam.members },
        { name: "PANTHER", kind: "cur", members: panther.members },
        { name: "Tool", kind: "gen", members: tool.members },
      ],
      12,
    );
    const n = topology([tool], [pfam, panther]).nMerges;
    $("db-status").textContent = all
      ? `${plural(n, "merge", "merges")} counted. That blames the tool for an overlap that is already in the databases.`
      : `${plural(n, "merge", "merges")} counted. The tool did nothing wrong: the databases overlap.`;
  }
  $("fig-db").addEventListener("change", drawDb);
  drawDb();

  function drawCopies() {
    const n = +$("k-copies").value;
    $("o-copies").textContent = n;
    const generated = Array.from({ length: n }, (_, i) => ({ family: `Tool ${i + 1}`, members: range(i ? 1 : 0, 12) }));
    const s = scorecard(generated, [{ family: "A", db: "toy", members: range(0, 12) }], new Set());
    $("copies-dots").innerHTML = rows(
      [
        { name: "Curated", kind: "cur", members: range(0, 12) },
        ...generated.map((g) => ({ name: g.family, kind: "gen", members: g.members })),
      ],
      12,
    );
    $("copies-nums").innerHTML = nums([
      ["mean best F1", f2(s.components.mean_f1)],
      ["splits", s.topo.nSplits],
      ["pairs of near-copies", s.topo.overlapPairs],
      ["proteins in 2+ families", Math.round(s.topo.multiFamilyFraction * 100) + "%"],
    ]);
  }
  $("k-copies").oninput = drawCopies;
  drawCopies();

  function drawMerging() {
    const kept = +$("k-kept").value;
    $("o-kept").textContent = kept;
    const a = range(0, 8);
    const b = range(8, 12);
    const merged = range(0, 8 + kept);
    $("merging-dots").innerHTML = rows(
      [
        { name: "Curated A", kind: "cur", members: a },
        { name: "Curated B", kind: "cur", members: b },
        { name: "Tool 1, before", kind: "gen", members: a },
        { name: "Tool 2, before", kind: "gen", members: b },
        { name: "Merged, after", kind: "gen", members: merged },
      ],
      12,
    );
    $("merging-nums").innerHTML = nums([
      ["proteins found before", "12 of 12"],
      ["proteins found after", `${merged.size} of 12`],
      ["best F1 of A", f2(pairMetrics(merged, a).f1)],
      ["best Jaccard of B", f2(pairMetrics(merged, b).jaccard)],
    ]);
    const lost = b.size - kept;
    $("merging-status").textContent =
      "B has no match of its own any more: lost during merging. " +
      (lost
        ? `${plural(lost, "protein is", "proteins are")} in no family` +
          (kept < b.size / 2 ? ", so B kept fewer than half." : ".")
        : "All its proteins are still in a family, so no protein is lost, only the border between A and B.");
  }
  $("k-kept").oninput = drawMerging;
  drawMerging();

  const REGISTRY = [
    ["bm0000001", "Q9X1J3/1-120", "family A"],
    ["bm0000002", "Q9X1J3/130-250", "family B"],
    ["bm0000003", "P12345", "decoy"],
  ];
  const known = new Set(REGISTRY.map((r) => r[0]));
  const NAMES = ["bm0000002", "bm0000002/5-98", "bm0000002_5_98/1-80", "protein_17"];
  // Peel coordinate endings one by one and look each form up, as bin/benchmark_ids.py does.
  function lookUp(name) {
    for (let id = name; ; ) {
      if (known.has(id)) return id;
      const shorter = id.replace(/(\/\d+-\d+|_\d+_\d+)$/, "");
      if (shorter === id) return null;
      id = shorter;
    }
  }
  $("ids-registry").innerHTML =
    `<thead><tr><th scope="col">Name in the universe</th><th scope="col">Source</th><th scope="col">Belongs to</th></tr></thead><tbody>` +
    REGISTRY.map((r) => `<tr><td><code>${r[0]}</code></td><td>${r[1]}</td><td>${r[2]}</td></tr>`).join("") +
    "</tbody>";
  $("ids-pick").insertAdjacentHTML(
    "beforeend",
    NAMES.map(
      (n, i) =>
        `<label class="radio"><input type="radio" name="rawid" value="${n}" ${i === 2 ? "checked" : ""}/> <code>${n}</code></label>`,
    ).join(""),
  );
  function drawIds() {
    const name = document.querySelector("input[name=rawid]:checked").value;
    const cut = name.split("/")[0];
    const say = (id, miss) => (id ? `found: ${id}` : miss);
    const line = (method, text) => `<tr><th scope="row">${method}</th><td>${text}</td></tr>`;
    $("ids-table").innerHTML =
      "<tbody>" +
      line("Compare the text", say(known.has(name) && name, "lost, no warning")) +
      line("Cut at the slash", say(known.has(cut) && cut, "lost, no warning")) +
      line("Look up in the registry", say(lookUp(name), "not found: counted and reported")) +
      "</tbody>";
  }
  $("ids-pick").addEventListener("change", drawIds);
  drawIds();

  /* ---------- Use A: the loop ---------- */

  const FRESH = 8;
  const quick = (u, t) => score(u, buildWith(u, { ...KNOBS, radius: t.radius, reach: t.reach })).composite;
  const onAll = (us, t) => mean(us.map((u) => quick(u, t)));
  let tuneSeed = 59;
  let tune = null;
  let tuneTimer = null;

  function newTune(seed) {
    const us = Array.from({ length: 4 + FRESH }, (_, i) => makeUniverse(seed * 100 + i));
    const arm = (name, train) => ({ name, train, trials: [], best: null, steps: search((t) => onAll(train, t), seed) });
    return {
      arms: [arm("1 universe", us.slice(0, 1)), arm("4 universes", us.slice(0, 4))],
      fresh: us.slice(4),
      done: false,
    };
  }
  function advance(t) {
    for (const arm of t.arms) {
      const next = arm.steps.next();
      if (next.done) t.done = true;
      else {
        arm.trials.push(next.value.trial);
        arm.best = next.value.best;
      }
    }
    if (t.done) for (const arm of t.arms) arm.exam = t.fresh.map((u) => quick(u, arm.best));
  }

  const X = { lo: LIMITS.reach[0], hi: LIMITS.reach[1], px: (v) => 40 + ((v - 1.5) / 12.5) * 306 };
  const Y = { lo: LIMITS.radius[0], hi: LIMITS.radius[1], px: (v) => 218 - ((v - 1.5) / 7.5) * 200 };
  // Seven steps of one blue; darker is better on light, brighter is better on dark (see style.css).
  const shade = (s) => Math.max(0, Math.min(6, Math.floor((s - 0.72) / 0.036)));
  function drawMap(svg, status, arm) {
    let out = `<path class="axis" d="M40 ${Y.px(Y.lo) + 8}H350M32 10V218"/>`;
    for (const v of [2, 6, 10, 14]) out += `<text x="${X.px(v)}" y="243" text-anchor="middle">${v}</text>`;
    for (const v of [2, 4, 6, 8]) out += `<text x="26" y="${Y.px(v) + 4}" text-anchor="end">${v}</text>`;
    out += `<text x="195" y="259" text-anchor="middle">reach</text><text transform="translate(9 118) rotate(-90)" text-anchor="middle">cluster width</text>`;
    const last = arm.trials.at(-1);
    if (last && !tune.done) {
      const { radius, reach } = last.box;
      out += `<rect class="box" x="${X.px(reach[0])}" y="${Y.px(radius[1])}" width="${X.px(reach[1]) - X.px(reach[0])}" height="${Y.px(radius[0]) - Y.px(radius[1])}"/>`;
    }
    for (const t of arm.trials)
      out += `<circle class="s${shade(t.score)}" cx="${X.px(t.reach)}" cy="${Y.px(t.radius)}" r="6"><title>cluster width ${t.radius}, reach ${t.reach}: ${f3(t.score)}</title></circle>`;
    if (arm.best) out += `<circle class="ring" cx="${X.px(arm.best.reach)}" cy="${Y.px(arm.best.radius)}" r="10"/>`;
    svg.innerHTML = out;
    status.textContent = last
      ? `${tune.done ? "Done after" : `Round ${last.round + 1} of 6,`} ${plural(arm.trials.length, "trial", "trials")}. ${tune.done ? "Best" : "Best so far"}: cluster width ${arm.best.radius}, reach ${arm.best.reach}, score ${f3(arm.best.score)}.`
      : "Not started.";
  }

  // Dots on one axis, one row per entry: { name, values, mean, tuned }.
  function strip(svg, list) {
    const min = Math.min(0.9, ...list.flatMap((r) => r.values));
    const tick = min < 0.75 ? 0.1 : 0.05;
    const lo = Math.floor(min / tick + 1e-9) * tick;
    const hi = 1;
    const px = (v) => 14 + ((Math.max(lo, v) - lo) / (hi - lo)) * 332;
    const bottom = list.length * 46 + 14;
    let out = "";
    for (let v = lo; v < hi + 1e-9; v += tick) {
      out += `<path class="grid" d="M${px(v)} 8V${bottom}"/><text x="${px(v)}" y="${bottom + 16}" text-anchor="middle">${v.toFixed(2)}</text>`;
    }
    list.forEach((r, i) => {
      const y = 38 + i * 46;
      out += `<text class="name" x="14" y="${y - 17}">${r.name}</text>`;
      for (const v of r.values)
        out += `<circle class="dot" cx="${px(v)}" cy="${y}" r="5"><title>${f3(v)}</title></circle>`;
      if (r.values.length) out += `<path class="mean" d="M${px(mean(r.values))} ${y - 11}v22"/>`;
      if (r.tuned)
        out += `<path class="tuned" d="M${px(r.tuned)} ${y - 8}l7 8-7 8-7-8Z"><title>score while tuning: ${f3(r.tuned)}</title></path>`;
    });
    svg.innerHTML = out;
  }

  function drawTune() {
    drawMap($("map1"), $("map1-s"), tune.arms[0]);
    drawMap($("map4"), $("map4-s"), tune.arms[1]);
    const list = tune.arms.map((a) => ({
      name: `Tuned on ${a.name}`,
      values: a.exam || [],
      tuned: tune.done ? a.best.score : 0,
    }));
    strip($("exam"), list);
    const [one, four] = tune.arms;
    $("exam-table").innerHTML = tune.done
      ? table(
          ["Exam", "Tuned on 1 universe", "Tuned on 4 universes"],
          one.exam.map((v, i) => [`Fresh universe ${i + 1}`, f3(v), f3(four.exam[i])]),
        )
      : "";
    const spell = (t) => `width ${t.radius}, reach ${t.reach}: ${f3(t.score)}`;
    $("trial-table").innerHTML = table(
      ["Trial", "On 1 universe", "On 4 universes"],
      one.trials.map((t, i) => [i + 1, spell(t), spell(four.trials[i])]),
    );
    $("exam-text").innerHTML = tune.done
      ? "Dot: one fresh universe. Bar: their mean. Diamond: the score the search had promised. " +
        tune.arms
          .map((a) => {
            const m = mean(a.exam);
            const gap = a.best.score - m;
            return `<strong>Tuned on ${a.name}:</strong> promised ${f3(a.best.score)}, got ${f3(m)} (${gap >= 0 ? `${f3(gap)} less` : `${f3(-gap)} more`}).`;
          })
          .join(" ")
      : "Run the search first.";
    $("tune-run").textContent = tuneTimer
      ? "Pause"
      : tune.done
        ? "Run it again"
        : tune.arms[0].trials.length
          ? "Continue"
          : "Run the search";
  }
  function stopTune() {
    clearInterval(tuneTimer);
    tuneTimer = null;
  }
  $("tune-run").onclick = () => {
    if (tuneTimer) stopTune();
    else {
      if (tune.done) tune = newTune(tuneSeed);
      if (calm.matches) while (!tune.done) advance(tune);
      else
        tuneTimer = setInterval(() => {
          advance(tune);
          if (tune.done) stopTune();
          drawTune();
        }, 260);
    }
    drawTune();
  };
  $("tune-skip").onclick = () => {
    stopTune();
    while (!tune.done) advance(tune);
    drawTune();
  };
  $("tune-new").onclick = () => {
    stopTune();
    tuneSeed = newSeed();
    tune = newTune(tuneSeed);
    drawTune();
  };
  $("tune-repeat").onclick = async () => {
    const button = $("tune-repeat");
    button.disabled = true;
    const gaps = [[], []];
    const exams = [[], []];
    const N = 12;
    for (let k = 0; k < N; k++) {
      $("repeat-text").textContent = `Experiment ${k + 1} of ${N}…`;
      await new Promise((r) => setTimeout(r, 20));
      const t = newTune(newSeed());
      while (!t.done) advance(t);
      t.arms.forEach((a, i) => {
        exams[i].push(mean(a.exam));
        gaps[i].push(a.best.score - mean(a.exam));
      });
    }
    const better = exams[1].filter((v, i) => v > exams[0][i]).length;
    $("repeat-text").textContent =
      `In ${N} new experiments, tuning on 1 universe promised on average ${f3(mean(gaps[0]))} more than it kept. Tuning on 4 universes promised ${f3(mean(gaps[1]))} more. ` +
      `The 4-universe settings did better in the exam ${better} of ${N} times.`;
    button.disabled = false;
  };
  tune = newTune(tuneSeed);
  drawTune();

  /* ---------- Use B: three toy tools ---------- */

  const TOOLS = [
    ["Tight", "clusters close proteins and stops there", (u) => build(u, { radius: 4, reach: 0, minSize: 4, join: 2 })],
    [
      "Wide",
      "clusters, then recruits far around each centre",
      (u) => build(u, { radius: 5, reach: 8.5, minSize: 4, join: 0.5 }),
    ],
    ["Chain", "links neighbour to neighbour to neighbour", (u) => chain(u, { step: 3, minSize: 4 })],
  ];
  $("cmp-skies").innerHTML = TOOLS.map(
    ([name, how], i) =>
      `<figure><svg class="sky" id="cmp-sky-${i}" role="img" aria-label="Families made by the toy tool ${name}"></svg><figcaption><b>${name}</b> ${how}</figcaption></figure>`,
  ).join("");
  $("cmp-weights").insertAdjacentHTML(
    "beforeend",
    COMPONENTS.map(
      (c) =>
        `<label>${LABELS[c][0]} <output id="w-o-${c}">1</output><input type="range" id="w-${c}" min="0" max="3" step="1" value="1" /></label>`,
    ).join(""),
  );
  const many = Array.from({ length: 12 }, (_, i) => makeUniverse(300 + i));
  const manyScores = many.map((u) => TOOLS.map((t) => score(u, t[2](u)).components));
  let cmp = null;
  function newCompare(seed) {
    const u = makeUniverse(seed);
    const families = TOOLS.map((t) => t[2](u));
    cmp = { u, scores: families.map((g) => score(u, g)) };
    families.forEach((g, i) => sky($("cmp-sky-" + i), u, g));
    drawCompare();
  }
  function drawCompare() {
    const weights = Object.fromEntries(COMPONENTS.map((c) => [c, +$("w-" + c).value]));
    for (const c of COMPONENTS) $("w-o-" + c).textContent = weights[c];
    const none = !Object.values(weights).some(Boolean);
    const s = cmp.scores.map((x) => ({ ...x, composite: combine(x.components, weights) }));
    const rank = (i) => 1 + s.filter((x) => x.composite > s[i].composite).length;
    const row = (label, cell, cls = "") =>
      `<tr class="${cls}"><th scope="row">${label}</th>${s.map((x, i) => `<td>${cell(x, i)}</td>`).join("")}</tr>`;
    $("cmp-table").innerHTML =
      `<thead><tr><td></td>${TOOLS.map((t) => `<th scope="col">${t[0]}</th>`).join("")}</tr></thead><tbody>` +
      COMPONENTS.map((c) => row(LABELS[c][0], (x) => meter(x.components[c]) + f2(x.components[c]))).join("") +
      row("Splits", (x) => x.topo.nSplits) +
      row("Merges", (x) => x.topo.nMerges) +
      row("Decoys recruited", (x) => x.nDecoys) +
      row("Combined score (exploratory)", (x) => (none ? "no weights" : f3(x.composite)), "sum") +
      row("Rank", (_, i) => (none ? "none" : rank(i)), "sum") +
      "</tbody>";
    if (none) {
      $("cmp-text").textContent =
        "Give at least one part a weight above zero. POST refuses weights that add up to zero.";
      $("cmp-strip-text").textContent = "";
      $("cmp-strip").innerHTML = $("cmp-strip-table").innerHTML = "";
      return;
    }
    const top = TOOLS.filter((_, i) => rank(i) === 1).map((t) => t[0]);
    $("cmp-text").textContent =
      `Universe with seed ${cmp.u.seed}: ${top.join(" and ")} ${top.length > 1 ? "share" : "takes"} first place with these weights.`;

    const all = manyScores.map((tools) => tools.map((c) => combine(c, weights)));
    const perTool = TOOLS.map((_, i) => all.map((r) => r[i]));
    const wins = TOOLS.map((_, i) => all.filter((r) => r[i] === Math.max(...r)).length);
    strip(
      $("cmp-strip"),
      TOOLS.map((t, i) => ({ name: t[0], values: perTool[i] })),
    );
    $("cmp-strip-table").innerHTML = table(
      ["Universe", ...TOOLS.map((t) => t[0])],
      all.map((r, i) => [i + 1, ...r.map(f3)]),
    );
    $("cmp-strip-text").textContent =
      "Dot: one universe. Bar: the mean. " +
      TOOLS.map((t, i) => `${t[0]}: mean ${f3(mean(perTool[i]))}, first or shared first in ${wins[i]} of 12`).join(
        "; ",
      ) +
      ".";
  }
  $("cmp-weights").addEventListener("input", drawCompare);
  $("cmp-new").onclick = () => newCompare(newSeed());
  newCompare(4);
})();
