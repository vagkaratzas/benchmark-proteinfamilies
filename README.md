# benchmark-proteinfamilies

Sample manually curated InterPro families (`pre` workflow) and measure how well **any** protein-family
generation tool reconstructs them (`post` workflow). It answers: _which tool / parameter combinations
match the quality of manual curation?_

**[Interactive guide](https://vagkaratzas.github.io/benchmark-proteinfamilies/)**: why the universes are
random, what POST measures, how to tune one tool in a loop and how to compare several.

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
COMMON="--clustering_min_cluster_size 3 --skip_sequence_redundancy_removal -c conf/arms/trace.config"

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

The POST samplesheet row of an arm, where `<id>` is the `id` of its proteinfamilies samplesheet row:

| column           | value                                                                                                                                                                     |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `msa_dir`        | `<outdir>/families/<id>/<id>_full_msas.tar.gz`                                                                                                                            |
| `input_fasta`    | `<outdir>/qc/<id>/<id>.faa`                                                                                                                                               |
| `trace`          | the trace file `conf/arms/trace.config` writes, `<outdir>/pipeline_info/execution_trace_<timestamp>.txt`                                                                  |
| `clustering_tsv` | leave empty: `clustering/<id>/<id>.tsv` is the initial clustering, before the size filter and family generation, so the completeness check would warn on every honest run |

Each attempt of a run resumed with `-resume` writes its own trace file, and the last one lists the
tasks of earlier attempts as `CACHED`, which are not counted. For such an arm, put the rows of all its
trace files except the `CACHED` ones into one file, under one header, and give that file as `trace`.
Leave out `ABORTED` rows too: they have no completion time, so wall time would stay empty. Wall time
then includes the pauses between attempts.

## post-proteinfamilies

During the `post` `workflow_mode`, generated full-family MSAs are compared with the sampled original families. POST metrics resolve tool IDs through the PRE `id_registry.tsv` and score set intersections on `universe_id`; `parent_id` coverage is reported only as auxiliary QC and is not part of the ranking.

POST is samplesheet-driven:

```
sample,tool,msa_dir,clustering_tsv,input_fasta,trace
standard_lv1,proteinfamilies,/path/to/standard_lv1/families/use_case/use_case_full_msas.tar.gz,,/path/to/standard_lv1/qc/use_case/use_case.faa,/path/to/standard_lv1/pipeline_info/execution_trace_<timestamp>.txt
other_tool,mgnifams,/path/to/full_msa,,,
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

`sample` and `tool` may hold only letters, digits, `_`, `.` and `-`, and must start with a letter or
digit. The full paths of `msa_dir`, `clustering_tsv`, `input_fasta` and `trace` must not contain any of
`$ * ? [ ] { } \`.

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
post/<sample>/db_coverage/             family_coverage.csv, sequence_coverage.txt
post/<sample>/runtime/                 runtime.tsv
post/comparison/                       benchmark_comparison.csv  <- the ranked answer
                                       paired_comparison.csv     (every two runs, family by family)
pipeline_info/                         software_versions.yml
```

- `family_metrics.tsv`: one row for every generated/original pair with a non-empty `universe_id` intersection. `precision_denom=|G|`, `recall_denom=|O|`, `f1` is their harmonic mean, and `jaccard_denom=|G union O|`.
- `sequence_coverage.txt`: curated sequences recovered per `db_layer`. `input_loss` counts those absent from `input_fasta`, lost before family generation (empty without `input_fasta`).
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
- The three arms have run on one full universe only, which is not enough to rank them.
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
