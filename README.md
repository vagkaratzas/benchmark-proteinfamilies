# benchmark-proteinfamilies

Sample manually curated InterPro families (`pre` workflow) and measure how well **any** protein-family
generation tool reconstructs them (`post` workflow). It answers: _which tool / parameter combinations
match the quality of manual curation?_

**[Interactive guide](https://vagkaratzas.github.io/benchmark-proteinfamilies/)**: why the universes are
random, what POST measures, how to tune one tool in a loop and how to compare several.

**[Results for nf-core/proteinfamilies](#results-nf-coreproteinfamilies)**: which algorithm and settings were tested, on how
many universes, and what they support.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/metromap_dark.svg">
  <img alt="Metro map: PRE builds the benchmark universe, you run your own family tool on it, POST scores and compares the runs" src="docs/images/metromap_light.svg" width="900">
</picture>

Three steps:

1. **PRE** (runs once) — samples curated InterPro families from NCBIFAM, PANTHER, HAMAP and PFAM,
   adds SwissProt decoys, and emits `combined_decoy.faa` plus `id_registry.tsv` and `universe.sha256`.
2. **Your tool** — run outside this pipeline on `combined_decoy.faa`.
3. **POST** — ingests a samplesheet of one or more tool runs and emits a ranked cross-run report.

Protein-family tools do not round-trip sequence IDs: mgnifams emits `1814953751/178-297`,
proteinfamilies emits `2632373804_177_299/1-122`, curated originals are keyed `Q9X1J3/1-250`. PRE
therefore records identity at construction time in `id_registry.tsv`, and POST resolves every
observed ID through it instead of guessing. Keep those three PRE files together — POST needs all of
them, and it checks that they belong together.

Requires Nextflow >= 24.04.2. A container or conda profile is required alongside any executor profile.

> **Upgrading from v1.0.0?** Every parameter was renamed or replaced, and POST now needs the
> `id_registry.tsv` and `universe.sha256` that v1.0.0 did not produce — so a v1.0.0 universe cannot
> be scored by v2.0.0, and PRE must be rerun. See [CHANGELOG.md](CHANGELOG.md) for the mapping.

Contributing? See **[AGENTS.md](AGENTS.md)**.

## pre-proteinfamilies

During the `pre` `workflow_mode`, the InterPro hierarchy tree is parsed and sampled (different branches)
for NCBIFAM, PANTHER, HAMAP and PFAM protein families.
Their member amino acid sequences are compiled in a fasta file,
along with unrelated sequences from UniProt-SwissProt.

These decoys are proteins that no tool should put in a family. PRE draws a random pool of SwissProt
proteins (`--decoy_pool_factor`, 3 per decoy asked for, one per SwissProt protein name) and keeps
only those that are related

- to no sampled family: no DIAMOND hit (`--sensitive --masking 0`, e-value up to 1) and no `hmmsearch` hit of a
  profile built from each family (e-value up to 1);
- to no other decoy, by the same DIAMOND search, so decoys have next to nothing to form families with.

`pre/decoys/decoy_selection.tsv` counts what each step left out. PRE stops if the pool holds fewer
unrelated proteins than `--num_decoys`; raise `--decoy_pool_factor` then.

A configuration file can provide the following paths:

```
params {
    interpro_hierarchy_db = '/path/to/interpro/ParentChildTreeFile.txt'
    interpro_mapping_db   = '/path/to/interpro/interpro.xml.gz'
    skip_hamap            = false
    hamap_db              = '/path/to/hamap/hamap_alignments'
    ncbifam_db            = '/path/to/ncbifam/hmm_PGAP'
    panther_db            = '/path/to/panther/msa/PANTHER20.0_fasta'
    pfam_db               = '/path/to/pfam/37.2/seed/alignments'
    swissprot_db          = '/path/to/uniprot/fasta/uniprot_sprot_parsed.fasta'
}
```

When any of these seven `*_db` parameters is `null`, the PRE workflow downloads that database from
the matching `*_latest_link` parameter. Each database also has a `*_version` parameter, which is
recorded for provenance only — the link, not the version, decides what gets fetched.

Downloaded databases are published under `<outdir>/pre/databases`. To avoid refetching tens of GB on
the next run, point the matching `*_db` parameter at the published directory:

```bash
# first run downloads everything
nextflow run benchmark-proteinfamilies --workflow_mode pre --outdir results -profile singularity

# later runs reuse it
nextflow run benchmark-proteinfamilies --workflow_mode pre --outdir results2 -profile singularity \
    --pfam_db results/pre/databases/pfam \
    --panther_db results/pre/databases/panther
```

HAMAP is skipped by default (`--skip_hamap true`): no download link works. To include it, pass
`--skip_hamap false --hamap_db <directory of .msa files>`.

The four member databases can be skipped individually with `--skip_hamap`, `--skip_ncbifam`,
`--skip_panther` and `--skip_pfam`; at least one must remain enabled. InterPro and SwissProt cannot
be skipped: InterPro defines the curated families being sampled, and SwissProt supplies the decoys.

Example versions and formats of the databases can be found [here](#protein-families-database-links-and-versions).

Useful knobs: `--min_membership 25 --num_per_db 50 --num_decoys 10000`. Add `--seed 42` only to
reproduce a _specific_ PRE run — by default the family pool is intentionally random, because a fresh
pool per PRE run is the sampling design. Comparability across tool runs comes from every run scoring
against the same universe, which `universe.sha256` enforces, not from seeding.

An example run command looks like this:
`nextflow run benchmark-proteinfamilies -c slurm_benchmark.config -profile singularity,slurm --workflow_mode pre --outdir results -resume`

**PRE produces the artefacts POST needs:**

```
pre/combined_decoy.faa                             <- feed this to the family-generation tools
pre/id_registry.tsv
pre/universe.sha256
pre/families/sampled/sampled_fasta/                <- the curated originals
pre/families/sampled/updated_sampled_metadata.csv
pre/decoys/decoy_selection.tsv                     <- how many candidates each decoy filter dropped
pre/databases/                                     <- whatever was downloaded, for reuse
```

## nf-core/proteinfamilies 3.0.1

Give `pre/combined_decoy.faa` to proteinfamilies 3.0.1 as the `fasta` of its samplesheet (`id,fasta`),
once per arm. PRE also emits `id_registry.tsv` and `universe.sha256` beside it; POST needs all three.
The three arms run the same universe with proteinfamilies' defaults, except for:

```bash
COMMON="--clustering_min_cluster_size 3 --skip_sequence_redundancy_removal --save_intermediates -c conf/arms/trace.config"

# 1. standard_lv1: 3.0.1 as shipped (--linclust-version 1)
nextflow run nf-core/proteinfamilies -r 3.0.1 -profile singularity --input standard_lv1.csv --outdir standard_lv1 $COMMON

# 2. standard_linclust2: the MMseqs2 default (Linclust2); the config drops --linclust-version 1
nextflow run nf-core/proteinfamilies -r 3.0.1 -profile singularity --input standard_linclust2.csv --outdir standard_linclust2 $COMMON -c conf/arms/linclust2.config

# 3. iterative: mgnifam
nextflow run nf-core/proteinfamilies -r 3.0.1 -profile singularity --input iterative.csv --outdir iterative --family_generation_algorithm iterative $COMMON
```

`conf/arms/linclust2.config` holds the six `ext.args` selectors of proteinfamilies 3.0.1 without
`--linclust-version 1`; check it against that pipeline's `conf/modules.config` on every release.
Run the commands from a clone of this repository, or give the config files by full path.

`--save_intermediates` keeps the families from before merging, which POST needs to count what merging lost
and to say why a curated family was missed.

The POST samplesheet row of an arm, where `<id>` is the `id` of its proteinfamilies samplesheet row:

| column                    | value                                                                                                                                                                     |
| ------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `msa_dir`                 | `<outdir>/families/<id>/<id>_full_msas.tar.gz`                                                                                                                            |
| `input_fasta`             | `<outdir>/qc/<id>/<id>.faa`                                                                                                                                               |
| `trace`                   | the trace file `conf/arms/trace.config` writes, `<outdir>/pipeline_info/execution_trace_<timestamp>.txt`                                                                  |
| `clustering_tsv`          | leave empty: `clustering/<id>/<id>.tsv` is the initial clustering, before the size filter and family generation, so the completeness check would warn on every honest run |
| `families_before_merging` | `<outdir>/intermediates/fasta/hmmsearch_filtered_recruited/<id>` for `standard`, `<outdir>/intermediates/fasta/mgnifam_family_members/<id>` for `iterative`               |
| `merged_families`         | `<outdir>/families/<id>/<id>_merged_families.tsv`; written only if a merge produced a family, otherwise leave empty                                                       |
| `initial_clustering`      | `<outdir>/clustering/<id>/<id>.tsv`                                                                                                                                       |
| `min_cluster_size`        | the run's `--clustering_min_cluster_size`, 3 above                                                                                                                        |

Each attempt of a run resumed with `-resume` writes its own trace file, and the last one lists the
tasks of earlier attempts as `CACHED`, which are not counted. For such an arm, put the rows of all its
trace files except the `CACHED` ones into one file, under one header, and give that file as `trace`.
Leave out `ABORTED` rows too: they have no completion time, so wall time would stay empty. Wall time
then includes the pauses between attempts.

## post-proteinfamilies

During the `post` `workflow_mode`, generated full-family MSAs are compared with the sampled original families. POST metrics resolve tool IDs through the PRE `id_registry.tsv` and score set intersections on `universe_id`; `parent_id` coverage is reported only as auxiliary QC and is not part of the ranking.

POST is samplesheet-driven:

```
sample,tool,msa_dir,clustering_tsv,input_fasta,trace,families_before_merging,merged_families,initial_clustering,min_cluster_size
standard_lv1,proteinfamilies,/path/to/standard_lv1/families/use_case/use_case_full_msas.tar.gz,,/path/to/standard_lv1/qc/use_case/use_case.faa,/path/to/standard_lv1/pipeline_info/execution_trace_<timestamp>.txt,/path/to/standard_lv1/intermediates/fasta/hmmsearch_filtered_recruited/use_case,/path/to/standard_lv1/families/use_case/use_case_merged_families.tsv,/path/to/standard_lv1/clustering/use_case/use_case.tsv,3
other_tool,mgnifams,/path/to/full_msa,,,,,,,
```

`msa_dir` is **required** and must be the **full-family** MSA directory, not a seed MSA — a seed MSA
is not full family membership, and pointing at one measures something different. It can also be a
`.tar.gz` / `.tgz` of that directory, with the files at the top level or under one top directory
(proteinfamilies 3.0.1: `<id>_full_msas.tar.gz`). `clustering_tsv` is
optional. When it is present, POST runs the clustering investigation, cross-checks cluster IDs, and
uses that cross-check to detect exactly this seed-MSA misconfiguration; when absent, that process is
skipped.

`input_fasta` is optional: the uncompressed FASTA the tool consumed after its own preprocessing
(proteinfamilies 3.0.1: `qc/<id>/<id>.faa`). Every record must be a sequence of this universe under
its universe id, and every MSA member must be in it, or the run fails. POST then reports
`input_loss`, the curated sequences that preprocessing dropped. Take `msa_dir` and `input_fasta` from
the same tool run: members are checked by id only, so POST cannot see a mismatch between the two.

`trace` is optional: the Nextflow trace file of the tool run, written with `-c conf/arms/trace.config`
(it records `task_id,name,status,submit,complete,realtime,%cpu`, `submit` and `complete` as epoch
milliseconds). POST reports CPU hours (the sum over `COMPLETED` tasks of `realtime` x `%cpu`) and wall
time (the latest `complete` minus the earliest `submit` of the tasks that were not `CACHED`), beside
the counts of completed, failed, cached and incomplete tasks, in `post/<sample>/runtime/runtime.tsv`
and as columns of `benchmark_comparison.csv`. A run without a trace has empty cells there, not zero;
a trace whose dates are formatted instead of epoch milliseconds, or with a task that has no
completion time or completes before its submit (the clock was set back), gives CPU hours but no wall
time.

`families_before_merging` is optional, for a tool that merges families or removes redundant ones: its families
as they were before that, one alignment or FASTA per family, as a directory or a `.tar.gz` / `.tgz` of it.
POST then reports the curated sequences found before and after, overall and per database, so a loss shows at
the step where it happens. `merged_families` is optional too and needs `families_before_merging`: the table of
merges, tab-separated, with the columns `merged_family` and `members` (the source families, separated by commas,
named as their files). POST then counts what each source family kept. Both must come from the same run as
`msa_dir`. A table with a header only says that nothing merged; without a table those cells stay empty, not zero.
proteinfamilies `iterative` puts the families it rebuilt after a merge into the same folder, as
`<merged_family>_<n>`: POST leaves them out by the table, so always give it when the run wrote one.

`initial_clustering` and `min_cluster_size` are optional and go together: the clusters the tool built its
families from, as two columns separated by a tab, representative and member (MMseqs2's own table, with or
without whole headers in quotes), and the size from which it used a cluster. This is not `clustering_tsv`,
which holds the final families. With them and `families_before_merging`, POST gives each missed curated family
a reason. A tool that never merges or removes families can give its `msa_dir` as `families_before_merging`.

`sample` and `tool` may hold only letters, digits, `_`, `.` and `-`, and must start with a letter or
digit. The full paths in the samplesheet must not contain any of `$ * ? [ ] { } \`.

A configuration file must provide the PRE outputs used to build the tool input:

```
params {
    workflow_mode          = 'post'
    post_samplesheet       = '/path/to/post_samplesheet.csv'
    pre_id_registry        = '/path/to/pre/id_registry.tsv'
    pre_universe_fasta     = '/path/to/pre/combined_decoy.faa'
    pre_universe_sha256    = '/path/to/pre/universe.sha256'
    pre_sampled_metadata   = '/path/to/pre/families/sampled/updated_sampled_metadata.csv'
    pre_sampled_fasta_dir  = '/path/to/pre/families/sampled/sampled_fasta'
    association_threshold  = 0.1
    min_intersection_size  = 3
    scorecard_weights      = null
    skip_multiqc           = false
}
```

> **The tool runs and the PRE artefacts must come from the same experiment.** Universe ids repeat
> across PRE runs (`bm0000001` is in every universe), so the MSAs of a run on _another_ universe can
> pass with an `unmapped_fraction` of 0 and get a plausible, wrong score. Give `input_fasta`: it is
> the only check that the tool used _this_ universe. A high `unmapped_fraction` only catches ids that
> are not in this universe at all.
> POST also checks, before scoring, that the registry, universe and sampled references come from one
> PRE run. A registry from before `# registry_version=2` passes with a warning: its references
> cannot be checked.

An example run command looks like this:
`nextflow run benchmark-proteinfamilies -c slurm_benchmark.config -profile singularity,slurm --workflow_mode post --outdir results -resume`

### POST output

```
post/<sample>/reproducibility_stats/   jaccard_similarities.csv, jaccard_qc.tsv,
                                       unmapped.tsv, ambiguous.tsv, decoy_stats.csv
post/<sample>/family_metrics/          family_metrics.tsv        (tp/fp/fn, P/R/F1, jaccard)
post/<sample>/split_merge/             split_merge_summary.tsv, original_overlap_baseline.tsv
post/<sample>/scorecard/               scorecard.tsv
post/<sample>/db_coverage/             family_coverage.csv, sequence_coverage.txt, curated_sequences.tsv
post/<sample>/merging/                 merging_summary.tsv, source_families.tsv (with families_before_merging)
post/<sample>/missed_families/         missed_families.tsv, missed_families_summary.tsv
post/<sample>/runtime/                 runtime.tsv
post/comparison/                       benchmark_comparison.csv  <- the ranked answer
                                       paired_comparison.csv     (every two runs, family by family)
pipeline_info/                         software_versions.yml
```

- `family_metrics.tsv`: one row for every generated/original pair with a non-empty `universe_id` intersection. `precision_denom=|G|`, `recall_denom=|O|`, `f1` is their harmonic mean, and `jaccard_denom=|G union O|`.
- `sequence_coverage.txt`: curated sequences recovered per `db_layer`. `input_loss` counts those absent from `input_fasta`, lost before family generation (empty without `input_fasta`).
- `curated_sequences.tsv`: one row per member of a curated family, with `found` 1 if any generated family holds it, and `found_before_merging`.
- What merging and redundancy removal lost, for a row with `families_before_merging`. None of it enters the composite.
  - `sequence_coverage_before_merging` and `sequence_coverage_lost` (before minus after) in `scorecard.tsv`,
    `benchmark_comparison.csv` and the MultiQC report; per `db_layer` in `sequence_coverage.txt`
    (`matched_before_merging`, `match_percentage_before_merging`, `percentage_points_lost`).
  - With `merged_families`, beside them: `n_family_merges`, `n_source_families`, `n_source_sequences_lost` (sequences
    of the source families that no final family holds, each counted once, decoys included) and
    `n_source_families_below_half` (source families of which fewer than half the members are in any final family).
    This needs no curated families.
  - `source_families.tsv`: one row per source family, with its size before merging, its members in the merged
    family, and its members in any final family.
- `missed_families.tsv`: one row per curated family that no final family matches, that is, whose best Jaccard is
  below `match_threshold`. Stricter than `family_coverage`, which needs one shared sequence only. Each row has the
  number of sequences, the best Jaccard, the final families that hold a part of it (one sequence or more), the
  sequences found, and one `reason`, the first that fits:

  | reason                | meaning                                                                     | needs                                              |
  | --------------------- | --------------------------------------------------------------------------- | -------------------------------------------------- |
  | `lost_during_merging` | a family matched it before merging and redundancy removal                   | `families_before_merging`                          |
  | `no_starting_cluster` | no initial cluster of `min_cluster_size` or more holds any of its sequences | `families_before_merging` and `initial_clustering` |
  | `split`               | several final families hold a part of it                                    | the same                                           |
  | `partly_matched`      | one final family holds a part of it                                         | the same                                           |
  | `cluster_no_family`   | its sequences were in a starting cluster, but are in no final family        | the same                                           |
  | `unknown`             | the samplesheet row does not give the files that would tell                 |                                                    |

  `missed_families_summary.tsv` counts them per `db_layer` and for `all`; the counts for `all` are also in
  `scorecard.tsv`, `benchmark_comparison.csv` and the MultiQC report (`n_missed_*`). A reason that could not be
  checked has an empty count, not zero. None of it enters the composite.

- `split_merge_summary.tsv`: directional split/merge counts within each `db_layer`. Split associations use `precision(G,O)`; merge associations use `recall(G,O)`; both require `|G intersect O| >= min_intersection_size`. Two columns measure how far the generated families repeat each other: `n_high_overlap_generated_pairs` (pairs with a member Jaccard >= 0.5) and `multi_family_fraction` (share of the recruited sequences, decoys included, that sit in two or more families). Both are also in `benchmark_comparison.csv`; neither enters the composite.
- `scorecard.tsv`: an **EXPLORATORY** composite per run using `mean_f1`, `family_coverage`, `sequence_coverage`, `1 - decoy_recruitment_rate`, and `1 - split_merge_rate`, all keyed on `universe_id`.
- `post/comparison/benchmark_comparison.csv`: the deliverable — one row per tool run, ranked by the
  `EXPLORATORY` composite (rank 1 = highest, sorted descending), with every raw component published
  beside it so the ranking is auditable.

- `post/comparison/paired_comparison.csv`: every two runs over the same curated families. Each family
  counts with its best F1 in a run, any overlap, and with 0 if the run missed it. `mean_difference` is
  `run_a` minus `run_b` (`run_a` ranks higher), with a 95 % bootstrap interval (`ci95_low`, `ci95_high`;
  5000 draws, fixed seed) and the families that `run_a` does better, worse or within 0.01; one row for
  `all` and one per `db_layer`. The interval covers the choice of families, not a rerun of the tool or
  another universe. Not part of the composite.

  **Read F1 and the sequences together.** The best F1 of a family can rise while its sequences drop out of
  every generated family, for example when two fragments merge and the members of one end up nowhere. So
  each row also has the `sequence_coverage` of both runs and its difference, the curated sequences found
  by both runs or only one (`n_sequences_both`, `n_sequences_only_a`, `n_sequences_only_b`), and the
  curated families where a run holds fewer than half of the sequences that the other found
  (`n_families_a_loses_half`, `n_families_b_loses_half`). The MultiQC report shows the `all` rows; with
  more than 100 pairs, only those of the run ranked first.

- Decoy contamination: `curated_count` and `contaminating_decoy_count` in `decoy_stats.csv` count the
  decoys in a family that also holds curated sequences. `benchmark_comparison.csv` sums them as
  `contaminating_decoy_rows`, `n_contaminated_families` and `n_decoy_only_families`. They count MSA
  rows: two regions of one decoy count twice. Families of decoys only do not harm a
  curated family, so they are listed apart; PRE leaves few decoys that can form one. Not part of the composite.

A `sample` may not be named `comparison` or `multiqc`: those are folders of the report.

`match_threshold` (default 0.5, a reported family match) and `association_threshold` (default 0.1, an
edge considered for split/merge topology) are two different notions of "match" in one report — never
conflate them.

**Always check `jaccard_qc.tsv` first.** If `unmapped_fraction` is not ≈ 0, the IDs did not resolve
and no downstream number means anything.

### Known limits of the report

- The scorecard composite and its ranking ship labelled **EXPLORATORY**. Equal weights are
  arbitrary-but-defensible, and `association_threshold = 0.1` is a heuristic; every raw component is
  published so you can re-weight. Do not present the headline ranking as settled.
- A tool that fully renames sequences (hash IDs, integer reindexing) cannot be resolved against the
  registry. `unmapped_fraction` goes to 1.0 and the run fails loudly, by design; such a tool needs a
  per-tool mapping file.
- POST reopens the PRE files and `input_fasta` after it has checked them. Never rerun PRE into a folder
  that a POST run is reading.

### Protein families database links and versions

If internet access is unavailable on worker nodes, download and decompress the protein family SEED
alignments yourself and set the `*_db` parameters above. Otherwise leave them as `null` and let the
PRE workflow download each database from its `*_latest_link`.

```
DB  ver link    last_update size
NCBIFAM current https://ftp.ncbi.nlm.nih.gov/hmm/current/hmm_PGAP.SEED.tgz  2026-06-25 10:24    77M
PANTHER 20.0    https://data.pantherdb.org/ftp/panther_library/current_release/PANTHER20.0_fasta.tgz    2026-12-15 01:47    407M
HAMAP   -   none: the provider's FTP no longer holds an alignment archive (the former .../hamap/old/hamap_alignments.tar.gz returns 404)
PFAM    37.2    https://ftp.ebi.ac.uk/pub/databases/Pfam/releases/Pfam37.2/Pfam-A.seed.gz   2024-12-05 07:31    159M
```

NCBIFAM has two types of families; TIGRxxxxx and NFxxxxxx. PANTHER is tens of GB — make sure
`--outdir` has room for it.

> **These remote URLs have not been fetched in a run.** The download modules are exercised end to end
> against local fixture archives; on 2026-12-18 a header request to each link, with redirects limited
> to https, answered 200, except HAMAP (404, no replacement).

## Results: nf-core/proteinfamilies

What the benchmark says about [nf-core/proteinfamilies](https://nf-co.re/proteinfamilies), and which of its
defaults rest on it. Measured in December 2026 on the development version of 3.1.0
([`248eaef`](https://github.com/nf-core/proteinfamilies/commit/248eaef), mgnifam 5.0.0) and seven
universes from this pipeline (2.0.0); an eighth, made later, is added where a table says so. Each universe has
150 curated families (50 each from NCBIFAM, PANTHER and Pfam) and 10,000 SwissProt decoys, about 29,000 to
33,000 sequences in all.

**In short**

- `--family_generation_algorithm iterative` rebuilds curated families better than `standard` in all seven universes:
  mean best F1 0.977 against 0.917.
- Its families overlap more: 20 to 23% of its sequences sit in two or more families, against 2 to 5%. It also uses
  about 2.2 times the CPU time.
- Merging similar families at 0.8 instead of 0.9 (`--family_similarity_min_model_coverage`) gives the same F1 within
  the noise and less overlap, but in `standard` it loses curated sequences: 88.3% recovered against 89.2%. F1 does not
  show this. In `iterative` it costs almost nothing.
- Most of what `standard` loses while merging is lost at 0.9 already: 5.1 of 100 curated sequences, 5.9 at 0.8.
- In `standard`, 0.8 for recruiting too (`--recruit_min_model_coverage`) repairs a part of it and scores best: F1 0.937,
  92.5% recovered. In `iterative` it scored worse on the one universe tried, and both algorithms share the parameter,
  so this is not yet advice for a default.
- `--linclust-version 1` and Linclust2 (MMseqs2's own default) score the same.

### What was tested

| Setting                                                             | Values                            | Universes |
| ------------------------------------------------------------------- | --------------------------------- | --------- |
| `--family_generation_algorithm`                                     | `standard`, `iterative`           | 1 to 7    |
| `--family_similarity_min_model_coverage` (merging), both algorithms | 0.9, 0.85, 0.8, 0.7, 0.5          | 1 to 7    |
| The same at 0.9 and 0.8, both algorithms                            | 0.9, 0.8                          | 8         |
| Merging and `--recruit_min_model_coverage` both at 0.8, `standard`  | 0.8/0.8                           | 1 to 8    |
| Merging and `--recruit_min_model_coverage` both at 0.8, `iterative` | 0.8/0.8                           | 8         |
| MMseqs2 clustering, `standard` only                                 | `--linclust-version 1`, Linclust2 | 1 to 3    |

Every run also had `--clustering_min_cluster_size 3 --skip_sequence_redundancy_removal`; the rest were defaults.
Recruiting was at its default of 0.9 unless a table says otherwise. No other parameter was tested, so this says nothing
about the other defaults.

### Scores over all seven universes (1,050 curated families)

|                                                 | `standard`, 0.9 | `standard`, 0.8 | `iterative`, 0.9 | `iterative`, 0.8 |
| ----------------------------------------------- | --------------- | --------------- | ---------------- | ---------------- |
| Mean best F1, a missed family counting 0        | 0.917           | 0.920           | 0.977            | 0.977            |
| Mean best F1: NCBIFAM                           | 0.976           | 0.971           | 0.969            | 0.968            |
| Mean best F1: PANTHER                           | 0.844           | 0.851           | 0.986            | 0.986            |
| Mean best F1: Pfam                              | 0.931           | 0.937           | 0.978            | 0.979            |
| Curated families found                          | 1,046           | 1,044           | 1,047            | 1,047            |
| Curated sequences recovered                     | 89.2%           | 88.3%           | 99.5%            | 99.5%            |
| Sequences in two or more families               | 5.4%            | 2.3%            | 22.9%            | 20.4%            |
| Pairs of families that share half their members | 19              | 10              | 436              | 327              |
| Decoy rows in families with curated sequences   | 5               | 6               | 75               | 74               |
| Final families                                  | 1,600           | 1,434           | 1,332            | 1,273            |

Paired difference in best F1 per curated family, with a 95% bootstrap interval:

| Comparison                                | Mean difference | 95% interval     |
| ----------------------------------------- | --------------- | ---------------- |
| `iterative` minus `standard`, both at 0.9 | +0.060          | +0.050 to +0.070 |
| `iterative` minus `standard`, both at 0.8 | +0.058          | +0.048 to +0.067 |
| 0.8 minus 0.9, `standard`                 | +0.003          | -0.001 to +0.006 |
| 0.8 minus 0.9, `iterative`                | 0.000           | -0.001 to +0.001 |

- The gain of `iterative` comes from large, diverse families, which `standard` splits: +0.13 on PANTHER and +0.04 on
  Pfam at 0.8. On NCBIFAM the two are equal within the noise.
- Where two curated families are close relatives, `iterative` tends to join them. If close subfamilies must stay
  apart, `standard` is the safer choice.
- Linclust2 minus `--linclust-version 1`, `standard`, universes 1 to 3: -0.001 (-0.008 to +0.006).
- CPU time was compared on universes 1 to 3, where the runs had the machine to themselves: 14.2 hours for `iterative`,
  6.5 for `standard`.

### What merging loses

The pipeline recruits members for each family, merges similar families, and recruits again for the merged one. Members
that do not fit the merged model drop out. "0.8/0.9" is merging at 0.8 and recruiting at 0.9.

| Eight universes, 1,200 curated families                          | `standard` 0.9/0.9 | `standard` 0.8/0.9 | `standard` 0.8/0.8 | `iterative` 0.9/0.9 | `iterative` 0.8/0.9 |
| ---------------------------------------------------------------- | ------------------ | ------------------ | ------------------ | ------------------- | ------------------- |
| Mean best F1, a missed family counting 0                         | 0.917              | 0.920              | **0.937**          | 0.977               | 0.977               |
| Curated sequences found before merging                           | 94.3%              | 94.3%              | 96.4%              | 99.7%               | 99.7%               |
| Curated sequences found in the final families                    | 89.2%              | 88.3%              | **92.5%**          | 99.5%               | 99.5%               |
| Points lost in between                                           | 5.06               | 5.94               | 3.86               | 0.26                | 0.26                |
| Sequences of merged families in no final family                  | 6,626              | 8,576              | 5,403              | 144                 | 174                 |
| Merged families that kept fewer than half their members (of all) | 45 (1,054)         | 107 (1,300)        | 31 (1,331)         | 0 (980)             | 0 (1,080)           |
| Sequences in two or more families                                | 5.4%               | 2.4%               | 3.6%               | 22.6%               | 20.0%               |
| Mean precision of the best matches                               | 0.996              | 0.995              | 0.994              | 0.982               | 0.981               |

- **F1 hides the loss.** From 0.9/0.9 to 0.8/0.9, `standard` gains 0.0025 in mean F1 (95% interval -0.0009 to +0.0054)
  and loses 1,514 of 171,317 curated sequences. It recovers fewer in 7 of the 8 universes.
- **PANTHER carries it.** In universes 1 to 7, `standard` finds 89.3% of the PANTHER sequences before merging and 80.0%
  after it at 0.9, 78.5% at 0.8. NCBIFAM and Pfam lose 0.4 to 2.0 points.
- **0.8/0.8 in `standard`** beats 0.9/0.9 in each of the eight universes: F1 +0.020 (+0.015 to +0.025), and in PANTHER
  +0.049 (+0.037 to +0.060). It added two decoy rows over eight universes. It is not a gain for every family: in
  universes 1 to 7, 1,255 curated sequences are found only at 0.9/0.9 and 6,083 only at 0.8/0.8.
- **0.8/0.8 in `iterative`** ran on universe 8 only: F1 -0.010 (-0.025 to -0.000) and mean precision -0.013 against
  0.9/0.9, mostly from two merges of different curated families.

Which curated sequences only one of two runs finds, and why a curated family has no match (best Jaccard below 0.5, so
stricter than "found" above), in universes 1 to 7:

| Universes 1 to 7, 1,050 curated families                 | `standard` 0.9/0.9 | `standard` 0.8/0.9 | `standard` 0.8/0.8 | `iterative` 0.9/0.9 | `iterative` 0.8/0.9 |
| -------------------------------------------------------- | ------------------ | ------------------ | ------------------ | ------------------- | ------------------- |
| Curated sequences found, but not at 0.9/0.9              |                    | 1,013              | 6,083              |                     | 18                  |
| Curated sequences found at 0.9/0.9, but not here         |                    | 2,347              | 1,255              |                     | 27                  |
| Families that keep fewer than half of what 0.9/0.9 found |                    | 7                  | 5                  |                     | 0                   |
| **Curated families without a match**                     | 69                 | 66                 | 51                 | 21                  | 22                  |
| Lost during merging: matched before it, not after        | 16                 | 20                 | 17                 | 5                   | 6                   |
| No starting cluster: none of 3 or more holds any of it   | 3                  | 3                  | 3                  | 3                   | 3                   |
| Split: parts of it in several families                   | 47                 | 39                 | 28                 | 10                  | 10                  |
| Partly matched: a part of it in one family               | 3                  | 4                  | 2                  | 3                   | 3                   |
| In a starting cluster, but in no family                  | 0                  | 0                  | 1                  | 0                   | 0                   |

- Splits are the main reason in both algorithms, and `iterative` has about a quarter of them. That fewer are
  missed at 0.8/0.8 in `standard` comes from fewer splits, not from fewer families lost during merging.
- One such loss: NF012005 in universe 5 goes from F1 1 to 0 in `standard` when merging at 0.8. Its family of 34 merged
  with one other, and the merged family holds none of the 34.
- "Lost during merging" includes a family that went into a much larger one with all its sequences kept.

These numbers come from a separate script on the finished runs, written before POST had the metrics. POST now reports
them (see [POST output](#post-output)) and gives the same numbers on universe 1, `standard`, at 0.9/0.9 and 0.8/0.9.

### How the merge threshold was chosen

Universes 1 to 3 picked the candidates: 0.9, 0.8, 0.7 and 0.5 were run, and 0.7 and 0.5 were dropped because each
missed at least one more curated family than 0.8 in both algorithms. Universes 4 to 7 then decided between 0.9, 0.85 and 0.8. The rule was written down before
0.85 was run, but after 0.9 and 0.8 had been scored on universes 4 to 6: the highest F1, averaged over both algorithms;
values within 0.001 of each other count as equal, and then the lower overlap wins.

| Universes 4 to 7 (600 curated families) | 0.9    | 0.85   | **0.8** | 0.7    | 0.5    |
| --------------------------------------- | ------ | ------ | ------- | ------ | ------ |
| `standard`: mean best F1                | 0.9166 | 0.9165 | 0.9180  | 0.9200 | 0.9177 |
| `iterative`: mean best F1               | 0.9795 | 0.9791 | 0.9792  | 0.9783 | 0.9784 |
| **Average of the two**                  | 0.9481 | 0.9478 | 0.9486  | 0.9492 | 0.9481 |
| `standard`: families found              | 599    | 598    | 598     | 597    | 596    |
| `iterative`: families found             | 599    | 599    | 599     | 599    | 599    |
| `standard`: sequences in 2+ families    | 5.8%   | 2.6%   | 1.7%    | 1.2%   | 0.7%   |
| `iterative`: sequences in 2+ families   | 23.5%  | 22.0%  | 21.5%   | 16.4%  | 8.9%   |

So 0.8 won on overlap, not on accuracy: all five averages lie within 0.0014 of each other. Its price in `standard` is
one more missed family than at 0.9 in universes 4 to 7, two in all seven. Going down to 0.7 is a real alternative when
overlap matters most: it scores the same within the noise and overlaps less, but over all seven universes it misses two
more families than 0.8 in `standard` and one more in `iterative`, and it scores lower on NCBIFAM, whose families are
often close subfamilies.

The rule looked at F1 and overlap, not at lost sequences. With a limit of 0.5 points fewer curated sequences than
0.9/0.9, written down later for the runs with 0.8/0.8, 0.8/0.9 passes in `iterative` (0.01 points) and fails in
`standard` (0.89 points in universes 1 to 7). 0.8/0.8 passes in `standard` and has the highest F1.

### Limits

- No universe is held out for the threshold any more: universes 4 to 7 took part in the choice. The comparison of the
  two algorithms does not depend on it, since `iterative` leads by about the same margin at 0.9, the old default.
- Universe 8 was new when it ran, but on a later commit
  ([`cc60f3b`](https://github.com/nf-core/proteinfamilies/commit/cc60f3b)) and another machine. Every difference between
  settings is within one universe and one commit.
- 0.8/0.8 was tried on universes 1 to 7 after it had scored best in `standard` on universe 8.
- The universes hold single regions cut out by the databases, not whole proteins, and at most 33,000 sequences. Whole
  multi-domain proteins and millions of sequences may behave differently.
- F1 takes the best generated family for each curated one, so overlapping families cost nothing in it. Read the
  overlap rows next to it.
- The intervals cover the choice of families, not a rerun of the pipeline.

Universes 1 to 7 come from PRE with `--seed` 20261219, 20261226, 20261227, 20261228, 20261229, 20261230 and 20261231,
on Pfam 37.2, PANTHER 20.0, and the NCBIFAM, SwissProt and InterPro files of 19 December 2026. Universe 8 has seed 561266.

## Example file formats

If you supply your own `*_db` paths, each directory should hold one alignment file per family, in
whichever of these layouts that database uses. Format is detected by sniffing the file, not by
extension.

**NCBIFAM** — `NF000005.4.SEED`, FASTA-formatted (its `TIGRxxxxx.SEED` files are Stockholm instead):

```
>AAG34545.1/3-119
DQATPNLPSRDFDSTAAFYERLGFGIVFRDAGWMILQRGDLKLEFFAHPGLDPLASWFSCCLRLDDLAEFYRQCKSVGIQ
ETSSGYPRIHAPELQEWGGTMAALVDPDGTLLRLIQN
>WP_021018480.1/3-119
DQATPNLPSRDFDSTAAFYEKLGFRSVFRDSGWMILQRGDLILEFFAHPELDPLASWFSCCLRLDDLAGFYERCKSVGIQ
ETSRGYPRIHAPELQEWGGTMAALVDSDGTLLRLIQN
```

**PANTHER** — `PTHR10059.fasta`, FASTA with pipe-delimited cross-references in the header:

```
>BOVIN|Ensembl=ENSBTAG00000001570|UniProtKB=P11052
MWLQNLLLLGTVVCSFSAPTRPPNTATRPWQHVDAIKEALSLLNHSSDTDAVMNDTEVVS
EKFDSQEPTCLQTRLKLYKNGLQGSLTSLMGSLTMMATHYEKHCPPTPETSCGTQFISFK
>HUMAN|HGNC=2434|UniProtKB=P04141
MWLQSLLLLGTVACSISAPARSPSPSTQPWEHVNAIQEARRLLNLSRDTAAEMNETVEVI
SEMFDLQEPTCLQTRLELYKQGLRGSLTKLKGPLTMMASHYKQHCPPTPETSCATQIITF
```

**HAMAP** — `MF_00264.msa`, FASTA-formatted with a metadata-laden description line:

```
>A0A0S3QRG7_THET7 L=1  103.017  11200 pos.        1 -     230 [   21,    -4] T|A0A0S3QRG7|A0A0S3QRG7_THET7
--------------------MSVVELREIQALNTLVFETLGQPEKEREFKFKTLKRWGLD
LILGKKNGSETYFVSEYGKRHKGDVYTEDGVEYEVSEILEELPSNKKLFAHIEMKDGRAY
>C5A445_THEGJ L=1  134.298  14670 pos.        1 -     222 [   30,    -4] T|C5A445|C5A445_THEGJ
-----------------------------MLEGYYIVENTGVVPAERRFKFKDLKAWGYD
LHLGTIDGKEAYFVSRTGTHEEGETYTQDGREYHITETQREIPKNARLLARIVIERGQPY
```

**PFAM** — Stockholm, and the one database needing preprocessing: Pfam ships every family
concatenated in a single `Pfam-A.seed`, which the pipeline splits into one `PFxxxxx.sto` per family,
keyed on the `#=GF AC` accession. Supply either the original `Pfam-A.seed` via `--pfam_latest_link`,
or an already-split directory via `--pfam_db`.

```
# STOCKHOLM 1.0
#=GF ID   VWC
#=GF AC   PF00093.24
#=GF DE   von Willebrand factor type C domain
#=GF SQ   19
CO5A2_HUMAN/41-96     CT.QNGQMYLNRDIWKPAP........CQ.ICVCDN........GAILCDKIE..CQD.....VLDCADP......VTPPGECCP..VC
CO3A1_MOUSE/33-89     CS.HLGQSYESRDVWKPEP........CQ.ICVCDS........GSVLCDDII..CDEE....PLDCPNP......EIPFGECCA..IC
#=GC seq_cons         Ch.psGphYpss-sWpss.........Cp.hCsCps........uplhCcpl...Cs.......hsCsss........s.GECCs..hC
//
```
