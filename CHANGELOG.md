# benchmark-proteinfamilies: Changelog

Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning follows
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## v2.1.0 - 2027-01-01

### Added

- `paired_comparison.csv` and a new table in the MultiQC report show, next to the F1 difference of every two
  runs, the curated sequences found by both, only by one, the difference in `sequence_coverage`, and the
  curated families where a run holds fewer than half of what the other found. F1 alone can rise while
  sequences drop out of every family. `post/<sample>/db_coverage/curated_sequences.tsv` lists the sequences.
- Optional POST samplesheet columns `families_before_merging` and `merged_families`: POST reports the curated
  sequences found before merging and redundancy removal next to those found after, the sequences of merged
  families that end up in no final family, and the source families that keep fewer than half of their members.
  In `scorecard.tsv`, `benchmark_comparison.csv`, the MultiQC report, `sequence_coverage.txt` (per database)
  and `merging/source_families.tsv` (per source family). Cells stay empty for rows without these columns.
- POST gives each curated family that a run missed (best Jaccard below `match_threshold`) one reason: lost during
  merging, no starting cluster, split, partly matched, or in a cluster but in no family. One row per family in
  `missed_families/missed_families.tsv`, counts per database beside it, totals in `benchmark_comparison.csv` and the
  MultiQC report. It needs `families_before_merging` and the new optional samplesheet columns `initial_clustering`
  and `min_cluster_size`; without them the reason is `unknown`.

### Changed

- README and guide: results for nf-core/proteinfamilies now show what merging loses, why curated families are missed,
  and merging and recruiting both at 0.8, on eight universes, with the choice of 0.8 for both and its limits.
  `docs/scores-2026-12/` has the scores, seeds and checksums of every universe and the rules written before the runs.

## v2.0.0 - 2026-12-24

POST rewritten, PRE reworked. Major because every v1.0.0 parameter was renamed or replaced, and POST
now requires PRE artefacts v1.0.0 never produced.

Reason for the rewrite: v1.0.0 scored real tool output as zero without saying so. Metrics were set
intersections on raw ID strings, but tools do not round-trip IDs — on real mgnifams output
`record.id.split("/")[0]` resolved 95 of 486 IDs (80.45% dropped), giving Jaccard 0.0 against every
curated family and reporting it as a legitimate score.

### Breaking

PRE databases now use a uniform `*_db` / `*_latest_link` / `*_version` shape:

| v1.0.0                                              | v2.0.0                                               |
| --------------------------------------------------- | ---------------------------------------------------- |
| `interpo_hierarchy_file` (released name had a typo) | `interpro_hierarchy_db`                              |
| `id_mapping_file`                                   | `interpro_mapping_db`                                |
| `path_to_hamap` / `_ncbifam` / `_panther` / `_pfam` | `hamap_db` / `ncbifam_db` / `panther_db` / `pfam_db` |
| `path_to_swissprot`                                 | `swissprot_db`                                       |

POST takes a samplesheet of many runs instead of one run's paths:

| v1.0.0                                                     | v2.0.0                                          |
| ---------------------------------------------------------- | ----------------------------------------------- |
| `path_to_alignments`                                       | `msa_dir` column in `--post_samplesheet`        |
| `path_to_db_fasta`, `path_to_decoys`                       | `pre_universe_fasta`                            |
| `path_to_sampled_metadata`, `path_to_sampled_fasta_folder` | `pre_sampled_metadata`, `pre_sampled_fasta_dir` |
| `jaccard_similarity_threshold`                             | `match_threshold`                               |

- POST also requires `pre_id_registry` and `pre_universe_sha256`. **A v1.0.0 universe cannot be
  scored by v2.0.0** — rerun PRE.
- Unset path params defaulted to the _string_ `'null'`; now real `null`.
- `--outdir` is required and rejected when empty.
- Output layout: `pre/` and `post/<sample>/`.

### Added

- `id_registry.tsv` and `universe.sha256` from PRE. Registry columns: `universe_id, source_id,
parent_id, source_type, db_layer, family, coords, ungapped_len, seq_sha1`, under a
  `# registry_version=2` header. `universe_id` is the comparison key for every metric.
- `bin/benchmark_ids.py` — resolves observed IDs via a forward alias index plus an unordered
  coordinate lattice, disambiguating on the observed sequence when candidates tie. Ambiguity is a
  first-class status.
- Samplesheet POST (`sample,tool,msa_dir,clustering_tsv,input_fasta`): many runs per invocation,
  ranked against each other. `clustering_tsv` optional; when present it cross-checks MSA completeness.
- Metrics beyond Jaccard: per-family P/R/F1 (`family_metrics.tsv`), directional within-`db_layer`
  split/merge with an overlap baseline (`split_merge_summary.tsv`, `original_overlap_baseline.tsv`),
  an EXPLORATORY scorecard, and a ranked `benchmark_comparison.csv`.
- Loud ID-drift failure: `max_unmapped_fraction` / `max_ambiguous_fraction` gates, full
  `unmapped.tsv` / `ambiguous.tsv`, and a `universe.sha256` check in every result table.
- On-demand reference databases: six `DOWNLOAD_*` modules fetch any `*_db` left null from its
  `*_latest_link` and publish it under `<outdir>/pre/databases` for reuse.
- `--skip_hamap`, `--skip_ncbifam`, `--skip_panther`, `--skip_pfam`. At least one member database
  must stay enabled; InterPro and SwissProt are never skippable.
- MultiQC report, `--skip_multiqc`.
- `--seed` (default `null`) to reproduce a specific PRE run, accepted as an integer or a digit string
  from 0 to 4294967295. Sampling stays nondeterministic by design; comparability comes from
  `universe.sha256`. With no seed, PRE draws one, logs it and records it in the registry header
  (`# seed=<n>`), so any run can be replayed with `--seed <n>` (same databases and tool versions).
  A `-resume` of an unseeded PRE run draws a new seed and reruns from the sampling step; pass
  `--seed` to keep the cache. Every family pick takes the next number of the seeded stream; a seed
  used to repeat one draw, which picked one InterPro entry again and again.
- Sequences keep every residue of the curated alignment, in upper case. Lowercase letters (insert
  columns in Stockholm files) used to be deleted, which shortened 4.5 % of the Pfam 37.2 seed sequences.
- PRE picks each InterPro entry at most once per run, for one database. Entries outside the InterPro
  tree could be picked again, so a family could be sampled twice.
- `# references_sha256=<hex>` in the registry header: a digest of `updated_sampled_metadata.csv` and
  every file of `sampled_fasta/`, so the sampled references can be tied to their registry.
- `msa_dir` in the POST samplesheet may be a `.tar.gz` / `.tgz` of the MSAs, as proteinfamilies 3.0.0
  ships them (`<id>_full_msas.tar.gz`): regular files only, all at the top level or all under one top
  directory. Links, devices, absolute or `..` paths and deeper nesting fail the run.
- `SCORE_RUN`, one POST task per samplesheet row that computes every score of the run (it was 11
  tasks). In a sweep of 20 runs on a universe of 30,281 sequences it takes 3.4 instead of 38.8 CPU
  seconds per run, and 39 instead of 188 seconds in all. It first applies the `max_unmapped_fraction`,
  `max_ambiguous_fraction` and `min_universe_coverage` gates before any scoring, so a rejected row
  publishes no score files. A row with no MSA records, with
  a record that has a header and no sequence (a truncated file), or with two files for one family
  (`family_1.faa` and `family_1.sto`), now fails; the first used to
  score as 0 % unmapped. Files whose extension is not a known alignment one are named in a warning in
  the task's log. On `-resume` it reruns when a file inside `msa_dir` changed.
- `VERIFY_UNIVERSE`, run once before any scoring, also on `-resume`: the registry must list the ids and sequences of
  `combined_decoy.faa`, and a `# registry_version=2` registry must hold only opaque ids and match
  `pre_sampled_metadata` and `pre_sampled_fasta_dir` through its `# references_sha256`. A registry
  without the version line passes with a warning. Use `pre/id_registry.tsv`; the family-only
  `pre/families/sampled/id_registry.tsv`, which the README named, is now rejected.
- Optional POST samplesheet column `input_fasta`, the FASTA the tool consumed (proteinfamilies 3.0.0:
  `qc/<id>/<id>.faa`). A row fails if a record is not a sequence of this universe, or if an MSA
  member is not in it.
- `input_loss` column in `sequence_coverage.txt`: curated sequences per `db_layer` absent from
  `input_fasta`; empty without one.
- Optional POST samplesheet column `trace`, the Nextflow trace file of the tool run, and
  `conf/arms/trace.config` to write it (`submit` and `complete` as epoch milliseconds). `runtime.tsv`
  per sample (`post/<sample>/runtime/`) and the columns `cpu_hours`, `wall_hours`, `n_completed`,
  `n_failed`, `n_cached`, `n_incomplete` and `n_other` in `benchmark_comparison.csv`: CPU hours are
  the sum of `realtime` x `%cpu` over completed tasks, wall time runs from the earliest `submit` to
  the latest `complete` of the tasks that were not cached. Empty cells, not zero, for a run without
  a trace; every run keeps its comparison row.
- Overlap between the generated families, in `split_merge_summary.tsv`, `benchmark_comparison.csv` and
  the report: `n_high_overlap_generated_pairs` (pairs with a member Jaccard >= 0.5) and
  `multi_family_fraction` (share of the recruited sequences in two or more families). The F1 scores
  take the best family per original, so near-copies of a family cost a tool nothing there. Not part of
  the composite.
- `paired_comparison.csv`: every two runs of a samplesheet over the same curated families, with the mean
  difference of the best F1, a seeded 95 % bootstrap interval and better / worse / within 0.01 counts,
  overall and per `db_layer`.
- Decoy contamination: `curated_count` and `contaminating_decoy_count` in `decoy_stats.csv`;
  `contaminating_decoy_rows`, `n_contaminated_families` and `n_decoy_only_families` in
  `benchmark_comparison.csv`. Not part of the composite.
- Warnings of a scoring task (low universe coverage, skipped files) also reach the pipeline log.
- `--min_universe_coverage`, `--min_intersection_size`, `--association_threshold`,
  `--scorecard_weights`.
- Stricter decoys. A decoy used to be any SwissProt protein without a default DIAMOND hit to a sampled
  family; now it is related neither to a sampled family (sensitive DIAMOND search, plus a profile search
  with FAMSA and HMMER) nor to another decoy, so decoys hardly form families of their own.
  `pre/decoys/decoy_selection.tsv` counts what each filter dropped, and PRE fails when it finds fewer
  than `--num_decoys`. New parameter `--decoy_pool_factor` (default 3). The same `--seed` now gives
  other decoys; the sampled families stay the same. On one universe, a proteinfamilies run recruited 25
  of 10,000 decoys instead of 5,148. Composite scores do not compare with those of older universes.
- An [interactive guide](https://vagkaratzas.github.io/benchmark-proteinfamilies/) (`docs/`) and a metro
  map in the README.
- nf-core conformance: `nextflow_schema.json` + nf-schema validation, `pipeline_initialisation` /
  `pipeline_completion`, `tag` and `stub:` on every local module, `meta.yml` per module, pinned
  containers, `tower.yml`, `seqera` profile.
- Tests, none in v1.0.0: 119 nf-tests, 102 Python tests, a `benchmark_ids.py` self-check, and three
  offline fixture profiles (`test`, `test_pre`, `test_pre_download`).
- `conf/arms/linclust2.config`, for benchmarking proteinfamilies 3.0.1 with MMseqs2's default
  Linclust2: the six `ext.args` selectors of its `conf/modules.config` without
  `--linclust-version 1`, passed with `-c`. The README gains the commands of the three arms
  (`standard_lv1`, `standard_linclust2`, `iterative`) and the POST samplesheet row for each.
- Versions collected on the `versions` topic into `pipeline_info/software_versions.yml`.
- `nextflow lint` as a `pre-commit` hook.

### Changed

- `min_membership` counts the different sequences of a family, as extraction keeps them. It counted
  repeats too, so 708 of 7,231 NCBIFAM families passed the default of 25 with fewer. The same `--seed`
  now samples other families.
- Faster PRE preparation with the same result: about 3x from the first download to the sampled
  families.
- POST is tool-agnostic: `db_layer`s derived from the data instead of a hardcoded
  `["pfam","panther","ncbifam","hamap"]`, and alignment format sniffed from the first non-blank line
  instead of the extension.
- Jaccard pruned with an inverted index and parallelised, replacing an O(U×O) scan that re-parsed
  every original FASTA in its inner loop.
- Four `EXTRACT_*_METADATA` modules merged into one parameterised `EXTRACT_DB_METADATA`.
- Workflows split into `DOWNLOAD_DBS`, `GENERATE_DECOYS`, `SCORE_SAMPLES`, `REPORT_BENCHMARK`.
- POST samplesheet checks: `sample` and `tool` must match `^[A-Za-z0-9][A-Za-z0-9_.-]*$`, `msa_dir`
  must be a directory or a `.tar.gz` / `.tgz`, and `clustering_tsv` a file.
- Decoy headers cleaned like family headers, so the universe is uniformly pipe-free.
- Universe ids are opaque (`bm0000001`, ...), in `combined_decoy.faa`, `combined_db.faa` and
  `sampled_fasta/`; the cleaned source header moves to the new registry column `source_id`.
  Tools read a trailing `/<start>-<end>` as a slice and name hits in the coordinates of the parent
  (proteinfamilies 3.0.0: `X/10-200` hit on 3-180 becomes `X/12-189`), and older ones rewrite `/` to
  `_`, so a source id could come back naming another record. Families are numbered in sorted
  `(db_layer, family, source_id)` order, decoys after them in sorted `source_id` order.

### Fixed

- The POST report put all tables into one mixed section, and its plots drew one bar per tool, summing
  the runs of a parameter sweep. Each table now has its section and each run its bar.
- A gzipped `input_fasta` or `clustering_tsv` failed with a `UnicodeDecodeError`.
- `--scorecard_weights` accepted negative and `NaN` weights, which gave a composite above 1 or none.
- The download modules had no container, so under a container profile they ran with whatever `curl` and
  `python` the host had. They now pin one, and the folder of a `file://` link is mounted into it.
- PRE files that change while POST runs (a PRE rerun into the same folder) mixed two universes in one
  report; the run now fails.
- PRE paths of POST were read as glob patterns. They are now literal, and a full path holding any of
  `$ * ? [ ] { } \` is rejected, as in the samplesheet.
- Gzipped alignments other than `.fasta.gz`, `.fas.gz` and `.sto.gz` were skipped with a warning.
- A trace whose last row is cut short stopped the run; that task now counts as incomplete.
- A sample named `comparison` or `multiqc` published its scores inside the report folder; both names
  are now rejected.
- The POST MultiQC step failed on every run with `Missing output file(s) multiqc_data`: MultiQC names the
  data folder after the report file, so the module now expects `multiqc_report_data`.
- A source accession that looks like an opaque id (`bm0000001` on row `bm0000002`) made that id
  ambiguous in POST. A version 2 registry now resolves by exact universe id only.
- `--post_samplesheet 'runs[1].csv'` beside `runs1.csv` scored `runs1.csv`. The name is now literal. A
  samplesheet without rows, with two columns of one name, with an unknown column (`input_fast`) or
  with a row longer than the header now fails: each of these dropped an `input_fasta` without a word.
  Double-quoted fields are read as such, so a path may hold a comma.
- `--min_universe_coverage` was rejected on the command line, where Nextflow 26 passes it as a string.
- Samplesheet paths were read as glob patterns. They are now literal, and a full path holding any of
  `$ * ? [ ] { } \` is rejected: Nextflow stages inputs unquoted, so `arm[1].tar.gz` beside
  `arm1.tar.gz` would score `arm1.tar.gz`. A `clustering_tsv` named like a PRE output
  (`id_registry.tsv`) no longer collides with it.
- Download links reached the shell unquoted, so a `?a=1&b=2` link was cut at the `&`, and `curl` could
  follow a redirect to plain HTTP or FTP. The `DOWNLOAD_*` scripts now single-quote every link and
  pass `--proto '=https,file' --proto-redir '=https'`; a PRE run stops before any task if a
  `*_latest_link` is not an `https://` or `file://` URL made of letters, digits and `._~/:?=&%+-`.
- A HAMAP, NCBIFAM or PANTHER archive with two alignment files of one name in different folders kept
  only one of them, and so did an archive holding one member path twice. The download now fails.
- `panther_latest_link` pointed at PANTHER 19.0, gone from `current_release`; it now fetches
  PANTHER 20.0 (`panther_version` `20.0`). The HAMAP link (`.../hamap/old/hamap_alignments.tar.gz`)
  returns 404 and the provider no longer serves an alignment archive, so `skip_hamap` now defaults
  to `true`; use `--skip_hamap false --hamap_db <dir>` for your own copy.
- `calculate_jaccard_similarity.py` reduced IDs with `record.id.split("/")[0]` — handles `/start-end`
  but not `_start_end`, and mangles nested forms like `2632373804_177_299/1-122`. This is the 80.45%
  loss above.
- `investigate_matched_originals.py` filtered on `.fasta.gz` while the tools emit `.faa` / `.fas.gz`,
  so it loaded zero files and tagged every original family `vanished`.
- `combine_decoy_fasta.py` dropped curated members sharing a sequence across databases while
  `sampled_fasta/` still listed them. Its `seq in unique_sequences.values()` test was also O(n²) over
  ~10⁵ sequences; now a dict lookup.
- `convert_sampled_to_fasta.py` deduped on the raw record ID while writing the cleaned one, so `A.B`
  and `A|B` both emitted `A_B` — duplicate universe IDs.
- DIAMOND `makedb` was pinned to 2.1.8 while `blastp` was on 2.1.11.
- Two records whose cleaned ids collide (`A.B/1-40` and `A_B/1-40`), among families, among decoys,
  or a decoy against a family, kept the first sequence and dropped the other silently; now they
  share one id only if their sequences are equal, and PRE fails if two files disagree, naming both. A
  header repeated inside one alignment (NCBIFAM NF040854 holds two trims of three proteins) gives each
  sequence its own universe id; it used to stop about one default run in ten.
- An InterPro name starting with a double quote could swallow the candidate rows after it.
- A database file that could not be read was skipped as malformed, which silently shrank the pool of
  families; PRE now stops.
- A family key matching two alignment files (`NF000001.1.SEED` and `NF000001.2.SEED`) was counted
  twice, with the membership filter keeping the last count, and extraction read either file; PRE
  now fails naming both.

## v1.0.0 - 2026-04-03

Initial release, accompanying the paper.

<https://github.com/vagkaratzas/benchmark-proteinfamilies/releases/tag/v1.0.0>
