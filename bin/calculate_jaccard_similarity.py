#!/usr/bin/env python3
"""Jaccard similarity between every generated family and every curated original.

Similarity is computed on resolved `universe_id` sets, so it measures membership overlap and is
blind to how a tool wrote its headers.

Jaccard is symmetric and one-to-one: it says how well two families pair up, but it cannot tell a
tool that split one curated family into five from one that merged five into one. That is what
analyze_splits_merges.py is for -- do not read this score as a topology metric.

`jaccard_qc.tsv` records how many of the tool's IDs did not resolve; prepare_run.py has already
rejected a run with too many of them.
"""

import argparse
import csv
import statistics
from collections import Counter
from pathlib import Path

from benchmark_ids import load_registry, resolve
from post_common import (
    id_fractions,
    load_generated_families,
    load_original_families,
    open_text,
    rejected_rows,
    verify_universe_checksum,
    write_rejected,
)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Calculate Jaccard similarity between use-case MSAs and original family FASTAs."
    )
    parser.add_argument(
        "--members", required=True, help="members.tsv of prepare_run.py."
    )
    parser.add_argument(
        "--originals", required=True, help="originals.tsv of prepare_run.py."
    )
    parser.add_argument(
        "--id_registry", required=True, help="PRE id_registry.tsv for ID resolution."
    )
    parser.add_argument(
        "--pre_universe_fasta",
        required=True,
        help="PRE combined_decoy.faa used to build the registry.",
    )
    parser.add_argument(
        "--pre_universe_sha256",
        required=True,
        help="PRE universe.sha256 checksum file.",
    )
    parser.add_argument(
        "--output_file",
        required=True,
        help="Output TSV file for the similarity results.",
    )
    parser.add_argument("--unmapped_file", default="unmapped.tsv")
    parser.add_argument("--ambiguous_file", default="ambiguous.tsv")
    parser.add_argument("--qc_file", default="jaccard_qc.tsv")
    parser.add_argument(
        "--cluster_file",
        default=None,
        help="Optional 2-column rep-to-member clustering TSV to include in ID observability artifacts.",
    )
    parser.add_argument("--sample", default="")
    parser.add_argument("--tool", default="")
    parser.add_argument(
        "--similarity_threshold",
        type=float,
        default=0.5,
        help="Similarity threshold to filter matches (default: 0.5).",
    )
    return parser.parse_args()


def jaccard_similarity(set1, set2):
    intersection = set1 & set2
    union = set1 | set2
    return len(intersection) / len(union) if union else 0.0


def candidate_original_keys(members, originals, original_index, similarity_threshold):
    if similarity_threshold <= 0:
        return set(originals)

    candidates = set()
    for universe_id in members:
        candidates.update(original_index.get(universe_id, set()))
    return candidates


def similarity_rows(generated, originals, original_index, universe_sha256, args):
    rows = []
    for key in candidate_original_keys(
        generated["members"], originals, original_index, args.similarity_threshold
    ):
        original = originals[key]
        similarity = jaccard_similarity(generated["members"], original["members"])
        if similarity >= args.similarity_threshold:
            rows.append(
                {
                    "sample": args.sample,
                    "tool": args.tool,
                    "universe_sha256": universe_sha256,
                    "use_case_basename": generated["family"],
                    "original_basename": original["family"],
                    "similarity_score": f"{similarity:.3f}",
                    "use_case_layer": "use_case",
                    "db_layer": original["db_layer"],
                }
            )
    return rows


def resolve_cluster_observations(cluster_file, registry):
    unmapped = []
    ambiguous = []
    if not cluster_file:
        return unmapped, ambiguous
    path = Path(cluster_file)
    if not path.exists() or path.stat().st_size == 0:
        return unmapped, ambiguous

    with open_text(path) as handle:
        for line in handle:
            if not line.strip():
                continue
            fields = line.rstrip("\n").split()
            for role, raw_id in zip(("cluster_rep", "cluster_member"), fields[:2]):
                resolution = resolve(raw_id, registry)
                if resolution.status == "resolved":
                    continue
                row = {
                    "raw_id": raw_id,
                    "candidates": ",".join(sorted(resolution.candidates)),
                    "reason": f"{role}:{resolution.status}",
                }
                if resolution.status == "ambiguous":
                    ambiguous.append(row)
                else:
                    unmapped.append(row)
    return unmapped, ambiguous


def write_qc(
    path,
    args,
    universe_sha256,
    registry,
    n_raw,
    members,
    fragments,
    unmapped,
    ambiguous,
):
    fragment_values = list(fragments.values())
    mean_fragments = statistics.mean(fragment_values) if fragment_values else 0
    median_fragments = statistics.median(fragment_values) if fragment_values else 0
    universe_size = len(registry.rows)
    unmapped_fraction, ambiguous_fraction, universe_coverage = id_fractions(
        n_raw, members, unmapped, ambiguous, registry
    )

    with Path(path).open("w", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "sample",
                "tool",
                "universe_sha256",
                "membership_source",
                "n_raw_ids",
                "n_members_total",
                "universe_size",
                "universe_coverage",
                "unmapped_fraction",
                "ambiguous_fraction",
                "n_unmapped",
                "n_ambiguous",
                "mean_fragments",
                "median_fragments",
            ],
            delimiter="\t",
        )
        writer.writeheader()
        writer.writerow(
            {
                "sample": args.sample,
                "tool": args.tool,
                "universe_sha256": universe_sha256,
                "membership_source": "MSA",
                "n_raw_ids": n_raw,
                "n_members_total": len(members),
                "universe_size": universe_size,
                "universe_coverage": f"{universe_coverage:.6f}",
                "unmapped_fraction": f"{unmapped_fraction:.6f}",
                "ambiguous_fraction": f"{ambiguous_fraction:.6f}",
                "n_unmapped": len(unmapped),
                "n_ambiguous": len(ambiguous),
                "mean_fragments": f"{mean_fragments:.6f}",
                "median_fragments": f"{median_fragments:.6f}",
            }
        )


def main():
    args = parse_args()
    universe_sha256 = verify_universe_checksum(
        args.pre_universe_fasta, args.pre_universe_sha256
    )
    registry = load_registry(args.id_registry, args.pre_universe_fasta)
    originals = {
        (original["db_layer"], original["family"]): original
        for original in load_original_families(args.originals)
    }
    original_index = {}
    for key, original in originals.items():
        for universe_id in original["members"]:
            original_index.setdefault(universe_id, set()).add(key)

    all_members = set()
    all_fragments = {}
    all_unmapped = []
    all_ambiguous = []
    n_raw_total = 0
    output_rows = []
    for generated in load_generated_families(args.members):
        rows = generated["rows"]
        n_raw_total += len(rows)
        all_members |= generated["members"]
        all_unmapped += rejected_rows(rows, "unmapped")
        all_ambiguous += rejected_rows(rows, "ambiguous")
        raw_ids = {(row["universe_id"], row["raw_id"]) for row in rows}
        for universe_id, count in Counter(uid for uid, _raw in raw_ids if uid).items():
            all_fragments[universe_id] = max(all_fragments.get(universe_id, 0), count)
        output_rows += similarity_rows(
            generated, originals, original_index, universe_sha256, args
        )

    output_rows.sort(
        key=lambda row: (
            row["use_case_basename"],
            row["db_layer"],
            row["original_basename"],
            row["similarity_score"],
        )
    )

    with open(args.output_file, "w", newline="") as out_f:
        writer = csv.DictWriter(
            out_f,
            fieldnames=[
                "sample",
                "tool",
                "universe_sha256",
                "use_case_basename",
                "original_basename",
                "similarity_score",
                "use_case_layer",
                "db_layer",
            ],
            delimiter="\t",
        )
        writer.writeheader()
        writer.writerows(output_rows)

    cluster_unmapped, cluster_ambiguous = resolve_cluster_observations(
        args.cluster_file, registry
    )
    write_rejected(args.unmapped_file, all_unmapped + cluster_unmapped)
    write_rejected(args.ambiguous_file, all_ambiguous + cluster_ambiguous)
    write_qc(
        args.qc_file,
        args,
        universe_sha256,
        registry,
        n_raw_total,
        all_members,
        all_fragments,
        all_unmapped,
        all_ambiguous,
    )


if __name__ == "__main__":
    main()
