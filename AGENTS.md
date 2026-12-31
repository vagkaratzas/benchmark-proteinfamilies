# AGENTS.md

Guidance for coding agents (Claude Code, Codex, etc.) working in this repository.

## Working rules

- **Never push to remote.** Commit only when explicitly asked, one commit per feature.
- **Before a commit, run the build, lint, typecheck, and the relevant test suite** (see _Testing_).
- **Always use the `token-saviour` skill.**
- **Keep responses concise** — summarise rather than dumping full files, to stay inside output token
  limits.
- **`README.md` is for users of the pipeline; `AGENTS.md` is for developers.** Design rationale,
  measurements, conventions and risks belong here, not there.
- **These four files are the whole documentation set** (`README.md`, `AGENTS.md`, `CHANGELOG.md`,
  and `CLAUDE.md`, which only points here).
- **A user-visible change means a `CHANGELOG.md` entry** under the unreleased heading, in the same
  commit. User-visible means a parameter, an output, a default, or a behaviour someone running the
  pipeline would notice — not a refactor, a test, or a doc edit. Renaming or removing a parameter
  also needs a row in that release's _Breaking changes_ table.

## Project Overview

Nextflow DSL2 framework that benchmarks **any** protein-family generation tool against manually
curated InterPro families (HAMAP, NCBIFAM, PANTHER, PFAM). It answers: _which tool / parameter
combinations reconstruct curated families as well as human curators?_

Three steps:

1. **PRE** (runs once) — samples curated InterPro families, adds SwissProt decoys, emits
   `combined_decoy.faa` **plus `id_registry.tsv` and `universe.sha256`**.
2. **External tools** — run by the user, outside this pipeline, on `combined_decoy.faa`.
   Reference implementations: `nf-core/proteinfamilies` and `mgnifams`.
3. **POST** — ingests a samplesheet of tool runs, scores each against the curated originals, and
   emits a ranked cross-run report.

POST is tool-agnostic: no hardcoded database layers, file extensions, or protein-ID formats, and no
assumption that a tool emits anything beyond per-family MSAs.

## The single most important invariant

**Identity is recorded by PRE, never inferred by POST.**

Tools do not round-trip sequence IDs. mgnifams emits `1814953751/178-297`; proteinfamilies emits
`2632373804_177_299/1-122`; curated originals are keyed `Q9X1J3/1-250`. Every metric is a set
intersection on ID strings, so the old `record.id.split("/")[0]` silently dropped **80.45%** of real
mgnifams sequences, leaving Jaccard at 0.0 against every family — reported as a legitimate score.

PRE therefore writes `id_registry.tsv`:

```
# registry_version=2
universe_id  source_id  parent_id  source_type  db_layer  family  coords  ungapped_len  seq_sha1
```

The registry header also records `# seed=<n>` (PRE draws one when `--seed` is unset, so every run can
be replayed) and `# references_sha256=<hex>`: sha256 over one `<path>\t<sha256>` line per file,
sorted by path, for `updated_sampled_metadata.csv` (under that fixed name) and every file of
`sampled_fasta/` (as `sampled_fasta/<relative path>`); see `references_digest` in
`prepare_benchmark_fasta.py`.

- `universe_id` — the exact header in `combined_decoy.faa` (what tools were fed). **This is the
  comparison key for every metric.** Opaque, `bm<7 digits>`: families numbered in sorted
  `(db_layer, family, source_id)` order, then decoys in sorted `source_id` order. Tools read a
  trailing `/<start>-<end>` as a slice and name hits in the parent's coordinates (proteinfamilies
  3.0.0: `X/10-200` hit on 3-180 becomes `X/12-189`), and older ones rewrite `/` to `_`, so a source id
  in the universe could come back looking like another record's; an opaque id has no suffix to read. Opaque ids repeat across PRE
  runs, so ids alone never show which universe a file belongs to: `VERIFY_UNIVERSE` compares the
  registry with the universe FASTA by `seq_sha1` and with the sampled references by digest, and the
  optional `input_fasta` column ties a tool run to the universe by sequence.
- `source_id` — the cleaned source header (`.|=` -> `_`). Two records whose cleaned ids collide
  share one `universe_id` only if their ungapped sequences are equal; otherwise PRE fails.
  The exception is a header repeated inside one alignment file (NCBIFAM NF040854): each distinct
  sequence gets its own `universe_id`, so `source_id` is not unique in the registry.
  "Ungapped" drops `-` and `.` only and ignores case: lowercase letters are real residues. The rule
  (`ungap`) is copied in three scripts; `tests/test_ungap.py` keeps the copies equal.
- `parent_id` — protein accession. **Reporting only. Never a scoring key** — collapsing to the
  protein merges two unrelated curated domains of the same protein across families and inflates
  scores.
- `source_type ∈ {family, decoy}` — authoritative. Decoys are never inferred from ID shape.

`bin/benchmark_ids.py` resolves an observed ID via a **forward alias index** built from registry
rows (exact ids only for a version 2 registry: a source accession may equal another row's opaque id;
legacy registries, without the version line, also get `parent_id` aliases), plus an unordered
coordinate lattice; when several candidates survive it disambiguates on the
observed **sequence** (`seq_sha1`, then substring containment). Ambiguity is a first-class status,
never resolved arbitrarily.

Note the deliberate asymmetry: PRE strips only a trailing `/start-end` (curated alignments use no
other form), while `benchmark_ids.py` keeps both `/start-end` and `_start_end` when resolving tool
output. **PRE records truth; POST resolves drift.** Do not "unify" them.

The failure mode is silence, so POST fails loudly: `unmapped_fraction` / `ambiguous_fraction` gates,
full `unmapped.tsv` / `ambiguous.tsv` per run, and `universe.sha256`, checked and recorded in every
result table. The checksum covers the PRE files only: that a _tool run_ used this universe shows from
`input_fasta` alone, since ids repeat across universes and the unmapped gate does not see it.

**Measured, on real tool output** (registries built from the exact FASTA each pipeline consumed —
this needs no curated databases and is reproducible today):

| tool                    | universe                            | raw IDs | resolved | unmapped   | ambiguous | fragments/seq |
| ----------------------- | ----------------------------------- | ------- | -------- | ---------- | --------- | ------------- |
| nf-core/proteinfamilies | `mgnifams_input_small.faa` (50,000) | 115     | 115      | **0.0000** | 0.0000    | 1.00          |
| mgnifams                | `mgnifams_v2.fa` (26,949)           | 486     | 486      | **0.0000** | 0.0000    | **1.40**      |

mgnifams' 1.40 fragments per input sequence is the domain-shredding signal the design preserves
rather than discards. Against the same output the old `record.id.split("/")[0]` resolved 95/486 —
`'1814953751/178-297' -> '1814953751'`, not in the universe. That is the bug this design exists to
kill, and it is why every change here is checked against real output, not only fixtures.

### Rejected designs — do not re-litigate

Each of these was proposed, argued and rejected on evidence. Re-proposing one needs new evidence.

- **Regex canonicalisation of observed IDs against the universe** (the original design). Unsound:
  false attribution (`X_1_2/3-4` strips to a universe hit `X_1_2` when the true source was `X`),
  strip-order sensitivity on mixed suffixes, and legitimate input IDs ending `_12_34` silently
  reinterpreted as coordinates. Replaced by the registry — PRE knows the truth at construction time.
- **Collapsing to `parent_id` for scoring.** Merges two unrelated curated domains of the same protein
  across families and inflates scores. `universe_id` needs no collapsing: the tools are fed
  `combined_decoy.faa`, whose headers _are_ the `universe_id`s.
- **Flagging every coordinate-looking exact registry hit as ambiguous.** Over-triggers on legitimate
  inputs and pushes `ambiguous_fraction` toward the fail gate. Sequence disambiguation settles the
  real case (`X` vs `X_1_2` both present) using evidence already in hand.
- **Generating aliases backward from the observed ID.** `sp|P12345|NAME -> P12345` is not a registry
  key, so every decoy resolved to unmapped. Aliases are built **forward from registry rows**.
- **A separate `membership_dir` / `generated_fasta_dir` samplesheet column.** Dropped by the user;
  `membership_source = MSA` stated prominently in every report addresses the honesty concern without
  a schema change.
- **A hard `universe_coverage` gate.** A conservative tool legitimately recruits few sequences, so a
  hard gate false-fails good runs. It warns; `min_universe_coverage` (default `null`) opts in, and
  the `clustering_tsv` cross-check is the real seed-MSA detector.
- **Seeding PRE by default.** A fresh random family pool per run _is_ the sampling design;
  comparability comes from `universe.sha256`. `seed` stays `null`.

A withdrawn claim worth remembering: "a family cannot have two matches at Jaccard >= 0.5 by
definition" is **false** — `O={1,2}`, `G1={1}`, `G2={2}` gives two edges at exactly 0.5. That error
is why split/merge is defined directionally rather than off Jaccard.

## Running the Pipeline

Requires Nextflow >= 24.04.2 (developed against 26.04.4). A container/conda profile is required
alongside any executor profile. Production invocations are in `README.md`; these are the offline
developer smoke tests.

```bash
# offline smoke tests over the committed synthetic fixtures
nextflow run . -profile test,conda --outdir /tmp/post_test              # POST
nextflow run . -profile test_pre,conda --outdir /tmp/pre_test           # PRE, every *_db supplied
nextflow run . -profile test_pre_download,conda --outdir /tmp/pre_dl    # PRE via the DOWNLOAD_* path
```

`test_pre` and `test_pre_download` produce a byte-identical universe; they differ only in whether the
databases arrive from `conf/test_pre.config`'s fixture paths or are fetched by the `DOWNLOAD_*`
modules from `file://` fixture archives in `assets/fixtures/downloads/`. Both run with
`conda` or a container profile; `conf/base.config` mounts the folder of each `file://` link.

### Reference databases

Every database follows the same three-param shape:

| Param           | Meaning                                                          |
| --------------- | ---------------------------------------------------------------- |
| `*_db`          | path to a copy you already have; when set, nothing is downloaded |
| `*_latest_link` | URL fetched when `*_db` is null                                  |
| `*_version`     | **provenance only** — process `tag`, trace, execution report     |

`*_version` does not build the URL and does not select a release; the link does. Bump both together.

Downloaded databases are **published under `<outdir>/pre/databases`**, like any other output. That
is the whole reuse mechanism: point the matching `--*_db` at the published directory on the next run
instead of refetching tens of GB. There is no `storeDir` and no `--db_cache_dir` any more, so publish
somewhere with room, and remember `publish_dir_mode = 'copy'` duplicates rather than moves.

The four member databases (`hamap`, `ncbifam`, `panther`, `pfam`) are individually skippable via
`--skip_<db>`; InterPro and SwissProt are not, since one drives the sampling design and the other is
the decoy source. **At least one member database must survive** — `pipeline_initialisation` rejects
an all-skipped run rather than letting it deadlock on an empty channel downstream.

## Architecture

Routed in `main.nf` by `--workflow_mode` (`pre` | `post`), wrapped by
`subworkflows/local/pipeline_initialisation` (nf-schema `validateParameters()` + explicit assertions)
and `pipeline_completion`.

- **`workflows/pre.nf`** — parses the InterPro hierarchy, extracts metadata from however many
  member databases survived `--skip_*` (one keyed `DOWNLOAD_DBS.out.member_dbs` channel fanned out
  through one parameterised `EXTRACT_DB_METADATA`), samples families respecting tree structure,
  emits `sampled_fasta/`, `combined_db.faa`, `id_registry.tsv`, then picks decoys (see
  _Decoys_) and emits `combined_decoy.faa` + `universe.sha256`.
- **`workflows/post.nf`** — samplesheet-driven, one `meta` map per row, per-`${meta.id}` publishDir.
  `VERIFY_UNIVERSE` runs once and scoring takes the registry from it, so no row is scored before it
  passes. `SCORE_RUN` is one task per row: `bin/score_run.py` calls `prepare_run.py` (MSAs from a
  directory or tar.gz, the ID gates, then `members.tsv` and `originals.tsv` with every resolved id) and
  each scoring script's `main` in one process, so a rejected row publishes no score file.
  Jaccard, per-family P/R/F1, split/merge topology, decoy recruitment, coverage, scorecard,
  cross-run comparison, MultiQC.

### Layout

- `modules/local/` — 23 modules, each with `main.nf` + `environment.yml` + `meta.yml` + `tests/`, a
  `tag`, a `label` and a `stub:` block. `modules/nf-core/` — DIAMOND (`makedb`, `blastp`), MultiQC.
- `subworkflows/local/` — 7: `pipeline_initialisation`, `pipeline_completion`,
  `validate_post_samplesheet`, `download_dbs`, `generate_decoys` (PRE), `score_samples`,
  `report_benchmark` (POST).
- `bin/` — 30 Python scripts. `benchmark_ids.py` and `post_common.py` are **libraries**, not CLIs;
  `prepare_benchmark_fasta.py` is also imported by `verify_universe.py` for `references_digest`.
- `assets/fixtures/` — committed fixtures (universe, PRE, POST, db_metadata, expected goldens). The
  module tests reuse these; no module ships its own copy of test data.
- `tests/` — 23 Python test files (112 tests) + the 2 workflow nf-tests. Module nf-tests live beside
  their module, not here. `conf/` — `base.config` (resource labels), `modules.config` (publishing,
  `ext.when`).

**Versions** are collected on the global `versions` topic: every module emits
`tuple val("${task.process}"), val('<tool>'), eval("<cmd>"), topic: versions`, and
`PIPELINE_COMPLETION` drains the topic into `pipeline_info/software_versions.yml` for both modes.
There is no `versions.yml` and no collector process.

### Conventions that will bite you

- **`bin/` helper import.** Nextflow puts `bin/` on `PATH`, not `PYTHONPATH`. Modules that import
  `benchmark_ids` / `post_common` stage them as `path` inputs and start the script block with
  `export PYTHONPATH="\$PWD:\${PYTHONPATH:-}"`. A new import of `score_run.py` or of a script it calls
  goes into `ch_scoring_scripts` in `score_samples` too. The `:-` matters: `.command.sh` runs under
  `bash -ue`, so a bare `$PYTHONPATH` aborts the task when it is unset.
- **Every `bin/*.py` needs `#!/usr/bin/env python3` and the executable bit.** Losing either fails at
  runtime (exit 126, or `sh` trying to run `import`), and no `-stub` run will catch it.
- **`-stub` never executes the script block.** A green stub run proves the DAG, nothing more.
- **CLI numerics arrive as `String`** on Nextflow 26, while config defaults stay `Integer`. Numeric
  params in `nextflow_schema.json` therefore accept `["integer","string"]` with a numeric `pattern`;
  `pipeline_initialisation` coerces and enforces `> 0`. Do not "tighten" the schema back.
- **Groovy string truthiness.** `--skip_multiqc false` arrives as the String `"false"`, which is
  truthy. Coerce before testing.
- **`conf/base.config` holds production resource tiers.** Never lower a tier to make a test schedule;
  cap the test with `resourceLimits` in the profile.
- Never pass an empty `--outdir`: Nextflow publishes into a directory literally named `true`.
- **Nextflow stages inputs with an unescaped `ln`**, so the shell expands `$ * ? [ ] { }` in a user's
  path even after `file(..., glob: false)`: `arm[1].tar.gz` beside `arm1.tar.gz` silently staged
  `arm1.tar.gz` (26.10.7). `validate_post_samplesheet` rejects such paths; `stageAs` does not help.
- **Call `error` in the channel closure, not in a function it calls**: from a function the user sees
  only `Unexpected error [InvocationTargetException]`.
- **Never run `nextflow lint -format`.** The formatter deletes comments that sit inside a process
  `input:` / `output:` block — measured: 187 comment lines in, 163 out, `-harshil-alignment` or not.
  That is precisely where the modules explain their non-obvious emits (e.g. why the `DOWNLOAD_*`
  processes emit no versions at all). `nextflow lint .` (check only) is what runs in pre-commit and
  is what must stay clean.
- **A `storeDir` process cannot emit `topic: versions`.** A topic emit is a `tuple` output and
  Nextflow permits only `val`/`path` outputs alongside `storeDir`. This is why the `DOWNLOAD_*`
  modules emitted no versions while they used `storeDir`; they now publish normally and do emit.
  Reintroducing `storeDir` anywhere means giving up that module's version emit.
- **Boolean params need `["boolean","string"]` in the schema too**, for exactly the reason the
  numerics do: `--skip_pfam true` arrives as the String `"true"` and `validateParameters()` rejects
  it against a bare `boolean` before the workflow's own coercion ever runs. Only the bare-flag form
  `--skip_pfam` survives a boolean-only schema.
- **Alignment format is sniffed, never inferred from the extension.** Observed in the wild:
  `.clipkit` (FASTA-formatted), `.aln`, `.fas`, `.sto`, `.faa`, `.fasta`, `.afa`, each also as `.gz`.
  Detect Stockholm vs FASTA from the first non-blank line (`# STOCKHOLM` vs `>`); fall back to the
  extension only when sniffing is inconclusive. `.clipkit` says nothing about format.
- **Match families to files by exact mapping from the metadata CSV, never by prefix** — `PF1`
  prefix-matches `PF10`.

## Key Parameters

| Param                    | Default | Meaning                                                                                                                                                                                                               |
| ------------------------ | ------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `min_membership`         | 25      | minimum different (ungapped) sequences per family to be sampled                                                                                                                                                       |
| `num_per_db`             | 50      | families sampled per database                                                                                                                                                                                         |
| `num_decoys`             | 10000   | SwissProt decoys                                                                                                                                                                                                      |
| `decoy_pool_factor`      | 3       | SwissProt candidates drawn per decoy; about 40 % pass every filter at the defaults, fewer in a larger pool                                                                                                            |
| `seed`                   | `null`  | **nondeterministic by design.** A fresh random family pool per PRE run is the sampling design; cross-run comparability is enforced by `universe.sha256`, not by seeding. Set it only to reproduce a specific PRE run. |
| `match_threshold`        | 0.5     | a reported family match (was `jaccard_similarity_threshold`)                                                                                                                                                          |
| `association_threshold`  | 0.1     | an edge considered for split/merge topology                                                                                                                                                                           |
| `min_intersection_size`  | 3       | floor on \|G ∩ O\| for an association                                                                                                                                                                                 |
| `max_unmapped_fraction`  | 0.05    | hard fail above this                                                                                                                                                                                                  |
| `max_ambiguous_fraction` | 0.01    | hard fail above this                                                                                                                                                                                                  |
| `min_universe_coverage`  | `null`  | opt-in hard gate; low coverage otherwise only warns                                                                                                                                                                   |
| `scorecard_weights`      | `null`  | equal weights                                                                                                                                                                                                         |
| `skip_<db>`              | `false` | skip one of the four member databases (`hamap`, `ncbifam`, `panther`, `pfam`). At least one must stay enabled.                                                                                                        |

`match_threshold` and `association_threshold` are two different notions of "match" in one report —
never conflate them.

## POST samplesheet

```
sample,tool,msa_dir,clustering_tsv,input_fasta,trace,families_before_merging,merged_families,initial_clustering,min_cluster_size
```

`msa_dir` is **required** and is the sole membership source; it must point at the **full-family** MSA
directory, or a `.tar.gz` / `.tgz` of it, not a seed MSA. `clustering_tsv` is optional; when present it drives `cluster_count` and
cross-checks MSA completeness, and `score_run.py` writes `investigation/` only for a row that has one.

`input_fasta` is optional: the FASTA the tool consumed. `prepare_run.py` checks its records against the
registry by sequence and the MSA members against it by id only, since tools trim and realign.
`calculate_db_sequence_coverage.py` reports the originals absent from it as `input_loss`.

`trace` is optional: the Nextflow trace of the tool run, written with `conf/arms/trace.config`.
`calculate_runtime.py` (after the gates, so a rejected run publishes none) writes `runtime.tsv`, one
row per sample, empty cells without a trace; `compare_benchmark_runs.py` left-joins them by `sample`.
Wall time is the latest `complete` minus the earliest `submit` over tasks that are not `CACHED`
(a cached row repeats the timestamps of the run that made it); the trace config writes both as
epoch milliseconds (`submit:num`), so a time zone or daylight-saving change cannot skew it. They are
host clock times: a task that completes before its submit (clock set back), or one without a completion
time, leaves wall time empty. A clock set back between two tasks cannot be seen.

`families_before_merging` and `merged_families` are optional: what the tool had before it merged families or
removed redundant ones, and its table of merges. `prepare_run.py` puts them through the same id gates into
`members_before.tsv`, and fails when a source family has no file, which also catches the folder of the final
families given by mistake. A family that the table says a merge built (`<merged_family>` or
`<merged_family>_<n>`) is left out: proteinfamilies `iterative` publishes those in the same folder.
`calculate_merge_retention.py` writes `merging/`.

`initial_clustering` and `min_cluster_size` are optional and go together: the clusters the families started from,
not the final families of `clustering_tsv`. `prepare_run.py` writes those of the minimum size or more to
`starting_clusters.tsv`, after the same id gates. Names have no sequence there, so an ambiguous one stays ambiguous.

`hmm_dir` and `generated_fasta_dir` were deliberately removed: nothing consumed the former, and the
latter was redundant with `msa_dir` and silently broken (it filtered on `.fasta.gz` while both
reference tools emit `.faa`/`.fas.gz`, tagging every original family `vanished`).

## Metrics

Jaccard is symmetric and one-to-one, so it cannot distinguish a tool that splits one curated family
into five from one that merges five into one. Therefore:

- **P/R/F1 per matched (generated, original) pair**, on `universe_id` sets, denominators named in the
  output header.
- **Split / merge**, defined _directionally_ and **union-based** so counts are independent of file
  iteration order (a greedy left-to-right rule is order-dependent and wrong). Computed **within a
  `db_layer`**, because curated families overlap across databases — a Pfam/PANTHER pair is database
  redundancy, not a merge. An original-overlap baseline separates tool-caused merges from
  curation-caused ones.
- **Overlap between generated families** (`n_high_overlap_generated_pairs`, `multi_family_fraction`),
  over all of them, decoys included. F1 takes the best family per original, so near-copies cost
  nothing there. Reported beside the composite, not in it: the composite's weights are not validated
  yet.
- **Paired comparison**: best F1 per curated family next to the curated sequences each run of a pair
  found. F1 alone hid the cost of a looser merge threshold: on a real universe of 150 families the mean rose
  by 0.003 while 592 curated sequences were lost and 275 gained.
- **Merging**: curated sequences before and after merging, and what each source family of a merge kept in any
  final family. Reported beside the composite, not in it. Checked against a separate script on a real run
  (universe 1, `standard`, merging at 0.8 and 0.9): the same totals and the same row for all 316 source families.
- **Missed families**: one reason per curated family whose best Jaccard is below `match_threshold`, in a fixed
  order (`analyze_missed_families.py`), `unknown` rather than a guess when a file is not given. The first four
  come from the proteinfamilies paper (doi:10.1093/gigascience/giag009) and a release review;
  `cluster_no_family` covers what they leave open. Not in the composite. On universe 1, `standard`, all 28 missed
  families of two runs got the same reason as from a separate script.
- **Scorecard**, composed only of `universe_id`-keyed components. Ships labelled **EXPLORATORY**: the
  weights and `association_threshold` are heuristics, not validated on real runs.

## Decoys

A decoy must be a protein that belongs in no family, or the benchmark counts correct work as an
error. The first rule, "no default DIAMOND hit to a sampled family", was not enough (universe of 150
families, 10,000 decoys, 2026-12-24):

- Decoys were relatives of each other. SwissProt is full of orthologs, so 5,148 of the 10,000 were
  recruited by a real run, and 691 of its 918 families held decoys only.
- 245 decoys matched a sampled family's own profile (`hmmsearch`, e-value up to 0.001).

`GENERATE_DECOYS` therefore draws a pool, searches it once with DIAMOND against the families plus the
pool itself, and once with one profile per family, and takes a random set without any relation. The
e-value of 1 is deliberate: an unrelated protein lost by chance costs nothing. `--max-target-seqs 0`
matters: with DIAMOND's default of 25, related pool proteins could hide a hit to a family. So does
`--masking 0`: repeat masking hid zinc fingers, keratins and metallothioneins from each other. Profiles
come from up to 200 members per family; on that universe they missed none of the hits with an e-value
up to 0.01 that profiles of all members found.

On the same sampled families, the same run (`standard_lv1`) recruits 25 decoys instead of 5,148, with 5
decoy-only families instead of 691 and none mixed with curated sequences instead of 12. PRE takes about
70 s longer for it (164 against 96 s on 12 cores).

Two consequences. The composite does not compare with older universes: its split/merge part divides by
the number of families, which decoy-only families inflated. And decoys are the SwissProt proteins with
few relatives, shorter than the old ones (median 256 against 307 residues).

## NCBIFAM Note

NCBIFAM has two family ID formats (`TIGRxxxxx`, `NFxxxxxx`) **and** two alignment formats. Its `.SEED`
files are Stockholm _or_ FASTA, and its family id is derived with `fname.split(".")[0]`, **not**
`splitext` — so `NF000001.1.SEED` must yield `NF000001`. The other three databases use `splitext`.
`bin/extract_db_metadata.py` preserves this; `tests/test_extract_db_metadata.py` pins it. Two
versions of one family (`NF000001.1.SEED`, `NF000001.2.SEED`) share the key, so PRE fails naming
both. `prepare_benchmark_fasta.py` mirrors the same rule table, so the file counted is the file
extracted.

## Testing

CI runs only the self-checks, the Python tests (pipeline tests skipped) and `nextflow lint`. nf-tests
run locally only: run the ones a change touches, and the workflow tests before a release.

```bash
python3 bin/benchmark_ids.py                        # identity-core self-check
python3 -m unittest discover -s tests -p 'test_*.py'

# 119 nf-tests: real + stub per local module, id-collision cases, download link checks, 3 workflow stubs, 2 real PRE runs and real POST runs.
# The `+` APPENDS the container profile to the base `test` profile from nf-test.config, which
# supplies resourceLimits. Without the `+` it REPLACES it, and process_medium then asks for 36.GB
# and never schedules.
export NXF_SINGULARITY_CACHEDIR=<your path>
nf-test test --profile +singularity

nextflow lint .                                     # check only -- never -format, see above

# opt-in: runs PRE six times through the CLI to check that a recorded seed replays the universe
BENCHMARK_RUN_PIPELINE_TESTS=1 python3 -m unittest tests.test_seed_replay
# opt-in: runs POST seven times to check its CLI options and that -resume repeats the input checks
BENCHMARK_RUN_PIPELINE_TESTS=1 python3 -m unittest tests.test_post_cli
```

**Snapshots pin tool versions, so they are environment-sensitive.** Many module snapshots currently
fail on a drifted conda environment with `python`/`biopython` version mismatches while every file
md5 matches. Before blaming your change, get a baseline: `git worktree add --detach /tmp/base HEAD`
and run the suite there. Regenerate a snapshot only when its _content_ changed, and regenerate on
the reference environment rather than baking a local toolchain version into the repo.

Testing the modules against a container profile rather than host Python matters: two container
bugs (a pandas image pinned with both a tag and a digest, which Singularity refuses; and a
biopython import forced onto two modules whose images do not ship it) were invisible for as long
as the tests ran on the host interpreter.

Tests are expected to be **load-bearing**: each regression test here fails when its bug is
reintroduced (verified by mutation). If you add one, check it can fail.

## Linting

`pre-commit` enforces formatting; install once with `pip install pre-commit && pre-commit install`.
Hooks: prettier (Nextflow, YAML, Markdown), trailing-whitespace / end-of-file-fixer, ruff (`bin/`),
and `nextflow lint` in check-only mode. Run them all with `pre-commit run --all-files`.

## Documentation site

`docs/` is a static site, <https://vagkaratzas.github.io/benchmark-proteinfamilies/>: no build step, no
framework, no request to another site. It explains PRE, the tool step and POST with toy data drawn in
the browser. Results of real runs are in the section "Real results" only, and must equal the README's. GitHub Pages serves this folder from
`main`, so a change here is public once it is merged there.

- `index.html` holds the text. How decoys are chosen is described only in `<p id="decoy-text">`.
- `scores-2026-12/` holds the scores behind the "Real results" section and the README tables. Change them together.
- `metrics.js` repeats the definitions of `calculate_family_metrics.py`, `analyze_splits_merges.py` and
  `compute_scorecard.py`. Change it together with them, then run `node docs/metrics.check.js`.
- `toy.js` is the toy universe, the toy family builders and the search; `app.js` draws the figures. The
  tree figure repeats the blocking rule of `sample_interpro.py`.
- `images/metromap_{light,dark}.svg` are draw.io exports of `images/metromap.drawio`, also shown in the
  README. Redraw them when a step is added or removed.

Keep everything computed from toy data labelled as a toy, the composite labelled exploratory, and the
statement that the pipeline runs neither the tools nor the search loop. Preview:

```bash
python3 -m http.server -d docs 8080   # then open http://localhost:8080/
```

## Open risks

1. **The six `DOWNLOAD_*` remote URLs have never been fetched in a run.** `-profile test_pre_download`
   exercises the modules end to end — curl, tar, gunzip, `split_pfam_seed.py`, the non-empty
   assertions — but only against local `file://` fixture archives. A header request (redirects
   limited to https) on 2026-12-18 gave 200 for six links and 404 for HAMAP's
   `.../hamap/old/hamap_alignments.tar.gz`; the provider's FTP no longer holds an alignment archive,
   so `skip_hamap` defaults to `true` and HAMAP needs `--hamap_db`. PANTHER moved to 20.0.
2. **The download container has run with Singularity only** (2026-12-24, all six modules, same universe
   as with conda). The Docker image is built from the same package list and has not been run.
3. **The end-to-end benchmark has run on one set of families only** (seed 20261219, 150 families), with
   the old decoys for all arms and with the new ones for `standard_lv1`.
4. **The scorecard composite and `association_threshold = 0.1` are heuristics**, labelled
   EXPLORATORY until tuned on real runs with a threshold-sensitivity sweep. `min_intersection_size`
   blunts the worst of it but does not remove the arbitrariness.
5. **A tool that fully renames sequences** (hash IDs, integer reindexing) cannot be resolved against
   the registry; the run fails loudly on `unmapped_fraction`. Accepted limitation — such tools need a
   per-tool mapping file.
6. **Seed-vs-full MSA** is a user-configuration hazard mitigated by the `clustering_tsv` cross-check
   and warnings, not prevented.
7. PANTHER is tens of GB, so the download path is not fully testable on a laptop.

## Out of scope

Deliberately excluded; do not add without asking:

- Running the external family-generation pipelines from inside this pipeline. The benchmark is
  tool-agnostic precisely because it does not own the tool invocation.
- HMM retrieval benchmarking (`hmmsearch` vs `combined_decoy.faa`) — deferred by the user, which is
  why the samplesheet schema is kept additive so it can return without a breaking change.
- Domain-level re-projection of InterPro originals.
- Structural / functional-annotation metrics.
