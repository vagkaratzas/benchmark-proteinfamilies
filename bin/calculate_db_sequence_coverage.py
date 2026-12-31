#!/usr/bin/env python3
"""Fraction of curated sequences, per database layer, that a tool recovered.

The denominator is the curated originals actually present in the universe (from the registry), not
the size of the source database -- PRE only sampled part of it.

`input_loss` counts the originals missing from the FASTA the tool consumed: sequences its
preprocessing dropped, so no family generation could recover them. Empty without an `input_fasta`.
"""

import argparse
import csv
from collections import defaultdict
from pathlib import Path

from post_common import (
    load_generated_families,
    load_original_families,
    verify_universe_checksum,
)


def load_original_hits(original_counts_file):
    found = set()
    with Path(original_counts_file).open() as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        for row in reader:
            count = int(row.get("count", "0") or 0)
            if count > 0:
                found.add(row["universe_id"])
    return found


def compute_match_stats(originals, found_proteins, before=None):
    db_to_members = defaultdict(set)
    lost = defaultdict(set)
    has_input = False
    for family in originals:
        db_to_members[family["db_layer"]].update(family["members"])
        for row in family["rows"]:
            has_input = has_input or row["in_input_fasta"] != ""
            if row["in_input_fasta"] == "0":
                lost[family["db_layer"]].add(row["universe_id"])
    rows = []
    for db in sorted(db_to_members):
        total_unique = db_to_members[db]
        matched = total_unique.intersection(found_proteins)
        total_count = len(total_unique)
        matched_count = len(matched)
        percentage = (matched_count / total_count) * 100 if total_count else 0
        rows.append(
            {
                "db": db,
                "match_percentage": f"{percentage:.1f}",
                "matched": matched_count,
                "total": total_count,
                "input_loss": len(lost[db]) if has_input else "",
            }
        )
        if before is not None:
            n_before = len(total_unique & before)
            rows[-1] |= {
                "matched_before_merging": n_before,
                "match_percentage_before_merging": f"{100 * n_before / max(total_count, 1):.2f}",
                "percentage_points_lost": f"{100 * (n_before - matched_count) / max(total_count, 1):.2f}",
            }
    return rows


def write_curated_sequences(path, sample, originals, found, before):
    """Every member of every curated family, and whether any generated family holds it, at the end and
    before merging (empty if unknown)."""
    with Path(path).open("w", newline="") as out:
        writer = csv.writer(out, delimiter="\t")
        writer.writerow(
            [
                "sample",
                "db_layer",
                "family",
                "universe_id",
                "found",
                "found_before_merging",
            ]
        )
        for family in originals:
            for universe_id in sorted(family["members"]):
                writer.writerow(
                    [
                        sample,
                        family["db_layer"],
                        family["family"],
                        universe_id,
                        int(universe_id in found),
                        "" if before is None else int(universe_id in before),
                    ]
                )


def parse_args():
    parser = argparse.ArgumentParser(
        description="Compute DB-level sequence coverage from original hit counts."
    )
    parser.add_argument(
        "--original_counts", required=True, help="Path to original count TSV"
    )
    parser.add_argument(
        "--originals", required=True, help="originals.tsv of prepare_run.py."
    )
    parser.add_argument(
        "--members_before", help="Optional members_before.tsv of prepare_run.py."
    )
    parser.add_argument("--pre_universe_fasta", required=True)
    parser.add_argument("--pre_universe_sha256", required=True)
    parser.add_argument("--output", required=True, help="Output TSV path")
    parser.add_argument(
        "--sequences_output",
        default="curated_sequences.tsv",
        help="Output TSV with one row per curated family member.",
    )
    parser.add_argument("--sample", default="")
    parser.add_argument("--tool", default="")
    return parser.parse_args()


def main():
    args = parse_args()
    universe_sha256 = verify_universe_checksum(
        args.pre_universe_fasta, args.pre_universe_sha256
    )
    found_proteins = load_original_hits(args.original_counts)
    originals = load_original_families(args.originals)
    before = None
    if args.members_before:
        families = load_generated_families(args.members_before)
        before = set().union(*(family["members"] for family in families))
    rows = compute_match_stats(originals, found_proteins, before)
    write_curated_sequences(
        args.sequences_output, args.sample, originals, found_proteins, before
    )

    with Path(args.output).open("w", newline="") as out:
        writer = csv.DictWriter(
            out,
            fieldnames=[
                "sample",
                "tool",
                "universe_sha256",
                "db",
                "match_percentage",
                "matched",
                "total",
                "input_loss",
                "matched_before_merging",
                "match_percentage_before_merging",
                "percentage_points_lost",
            ],
            delimiter="\t",
        )
        writer.writeheader()
        for row in rows:
            row["sample"] = args.sample
            row["tool"] = args.tool
            row["universe_sha256"] = universe_sha256
            writer.writerow(row)


if __name__ == "__main__":
    main()
