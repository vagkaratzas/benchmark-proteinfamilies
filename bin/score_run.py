#!/usr/bin/env python3
"""Score one samplesheet row: prepare_run.py's gates first, then every scoring script, in one process.

Starting Python and reading the tables again costs more than any single score, so the scripts' own
`main` functions are called here in turn; `post_common.py` keeps the tables they share in memory.
Each output goes into the folder it is published under. A row that a gate rejects ends the task.
"""

import argparse
import gc
import sys
from pathlib import Path

import analyze_missed_families
import analyze_recruited_decoys
import analyze_splits_merges
import calculate_db_family_coverage
import calculate_db_sequence_coverage
import calculate_family_metrics
import calculate_jaccard_similarity
import calculate_merge_retention
import calculate_runtime
import calculate_sequence_stats
import compute_scorecard
import investigate_matched_originals
import prepare_run

FOLDERS = (
    "db_coverage",
    "family_metrics",
    "missed_families",
    "reproducibility_stats",
    "runtime",
    "scorecard",
    "sequence_coverage",
    "split_merge",
)


def parse_args():
    parser = argparse.ArgumentParser(description="Score one tool run.")
    parser.add_argument("--msas", required=True)
    parser.add_argument("--sample", required=True)
    parser.add_argument("--tool", required=True)
    parser.add_argument("--original_base_dir", required=True)
    parser.add_argument("--metadata", required=True)
    parser.add_argument("--id_registry", required=True)
    parser.add_argument("--pre_universe_fasta", required=True)
    parser.add_argument("--pre_universe_sha256", required=True)
    parser.add_argument("--match_threshold", required=True)
    parser.add_argument("--association_threshold", required=True)
    parser.add_argument("--min_intersection_size", required=True)
    parser.add_argument("--max_unmapped_fraction", required=True)
    parser.add_argument("--max_ambiguous_fraction", required=True)
    parser.add_argument("--min_universe_coverage")
    parser.add_argument("--scorecard_weights")
    parser.add_argument("--clustering_tsv")
    parser.add_argument("--input_fasta")
    parser.add_argument("--trace")
    parser.add_argument("--families_before")
    parser.add_argument("--merged_families")
    parser.add_argument("--initial_clustering")
    parser.add_argument("--min_cluster_size")
    return parser.parse_args()


def call(module, *option_sets, **options):
    """Run a script's `main` with these options; one that is None is left out."""
    sys.argv = [module.__name__]
    for name, value in {
        key: value for group in (*option_sets, options) for key, value in group.items()
    }.items():
        if value is not None:
            sys.argv.append(f"--{name}={value}")
    module.main()


def main():
    # The tables are many small dicts that live to the end: scanning them for garbage took a third
    # of the time and frees nothing.
    gc.disable()
    args = parse_args()
    universe = {
        "pre_universe_fasta": args.pre_universe_fasta,
        "pre_universe_sha256": args.pre_universe_sha256,
    }
    registry = {"id_registry": args.id_registry}
    references = {
        "original_base_dir": args.original_base_dir,
        "metadata": args.metadata,
    }
    gates = {
        "max_unmapped_fraction": args.max_unmapped_fraction,
        "max_ambiguous_fraction": args.max_ambiguous_fraction,
        "min_universe_coverage": args.min_universe_coverage,
    }
    run = {"sample": args.sample, "tool": args.tool}
    members = {"members": "members.tsv"}
    originals = {"originals": "originals.tsv"}

    call(
        prepare_run,
        universe,
        registry,
        references,
        gates,
        msas=args.msas,
        output_dir="msas",
        input_fasta=args.input_fasta,
        families_before=args.families_before,
        merged_families=args.merged_families,
        initial_clustering=args.initial_clustering,
        min_cluster_size=args.min_cluster_size,
    )
    before = {"members_before": "members_before.tsv" if args.families_before else None}
    for folder in FOLDERS:
        Path(folder).mkdir()
    call(calculate_runtime, run, trace=args.trace, output="runtime/runtime.tsv")
    call(
        calculate_sequence_stats,
        run,
        universe,
        registry,
        members,
        output_prefix="sequence_coverage/sequence",
    )
    call(
        calculate_db_sequence_coverage,
        run,
        universe,
        originals,
        before,
        original_counts="sequence_coverage/sequence_original_counts.txt",
        output="db_coverage/sequence_coverage.txt",
        sequences_output="db_coverage/curated_sequences.tsv",
    )
    call(
        analyze_recruited_decoys,
        run,
        universe,
        members,
        output_csv="reproducibility_stats/decoy_stats.csv",
    )
    call(
        calculate_jaccard_similarity,
        run,
        universe,
        registry,
        members,
        originals,
        cluster_file=args.clustering_tsv,
        similarity_threshold=args.match_threshold,
        output_file="reproducibility_stats/jaccard_similarities.csv",
        unmapped_file="reproducibility_stats/unmapped.tsv",
        ambiguous_file="reproducibility_stats/ambiguous.tsv",
        qc_file="reproducibility_stats/jaccard_qc.tsv",
    )
    call(
        calculate_db_family_coverage,
        run,
        universe,
        originals,
        similarity_results="reproducibility_stats/jaccard_similarities.csv",
        output_file="db_coverage/family_coverage.csv",
    )
    call(
        calculate_family_metrics,
        run,
        universe,
        members,
        originals,
        output_file="family_metrics/family_metrics.tsv",
        mqc_csv="family_metrics/family_metrics_mqc.csv",
    )
    call(
        analyze_splits_merges,
        run,
        universe,
        members,
        originals,
        association_threshold=args.association_threshold,
        min_intersection_size=args.min_intersection_size,
        output_file="split_merge/split_merge_summary.tsv",
        original_overlap_file="split_merge/original_overlap_baseline.tsv",
        mqc_csv="split_merge/split_merge_summary_mqc.csv",
    )
    call(
        analyze_missed_families,
        run,
        members,
        before,
        originals,
        starting_clusters="starting_clusters.tsv" if args.initial_clustering else None,
        match_threshold=args.match_threshold,
        output="missed_families/missed_families.tsv",
        summary_output="missed_families/missed_families_summary.tsv",
    )
    merging_summary = None
    if args.families_before:
        Path("merging").mkdir()
        merging_summary = "merging/merging_summary.tsv"
        call(
            calculate_merge_retention,
            run,
            members,
            before,
            originals,
            merged_families=args.merged_families,
            sources_output="merging/source_families.tsv",
            summary_output=merging_summary,
        )
    call(
        compute_scorecard,
        run,
        universe,
        members,
        originals,
        weights=args.scorecard_weights,
        family_metrics="family_metrics/family_metrics.tsv",
        split_merge_summary="split_merge/split_merge_summary.tsv",
        missed_summary="missed_families/missed_families_summary.tsv",
        merging_summary=merging_summary,
        output_file="scorecard/scorecard.tsv",
        mqc_csv="scorecard/scorecard_mqc.csv",
    )
    if args.clustering_tsv:
        Path("investigation").mkdir()
        call(
            investigate_matched_originals,
            run,
            universe,
            registry,
            members,
            originals,
            cluster_file=args.clustering_tsv,
            metadata=args.metadata,
            output="investigation/metadata.tsv",
            cluster_log="investigation/all_clusters.txt",
            match_log="investigation/all_matches.txt",
        )


if __name__ == "__main__":
    main()
