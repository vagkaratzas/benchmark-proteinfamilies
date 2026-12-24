#!/usr/bin/env python3
"""Count the SwissProt decoys a tool pulled into its families.

Decoys are proteins PRE established have no curated family, so every decoy inside a generated
family is a false positive. Decoy membership is read from the registry's `source_type` column --
never inferred from the shape of an ID, which would misclassify any tool that rewrites headers.

`contaminating_decoy_count` is `decoy_count` of a family that also holds curated sequences, and 0 in a
decoy-only family: decoys that group with each other are no harm to a curated family.
"""

import argparse
import csv
from collections import Counter
from pathlib import Path

from post_common import load_generated_families, verify_universe_checksum


def parse_args():
    parser = argparse.ArgumentParser(
        description="Count registry-labelled decoy sequences in MSAs and output stats."
    )
    parser.add_argument(
        "--members", required=True, help="members.tsv of prepare_run.py."
    )
    parser.add_argument("--pre_universe_fasta", required=True)
    parser.add_argument("--pre_universe_sha256", required=True)
    parser.add_argument("--output_csv", required=True, help="Output CSV filename.")
    parser.add_argument("--sample", default="")
    parser.add_argument("--tool", default="")
    return parser.parse_args()


def family_row(family):
    statuses = Counter(row["status"] for row in family["rows"])
    sources = Counter(row["source_type"] for row in family["rows"])
    total = len(family["rows"])
    return {
        "family": family["family"],
        "decoy_count": sources["decoy"],
        "total_sequences": total,
        "decoy_percentage": (sources["decoy"] / total * 100) if total else 0,
        "unmapped_count": statuses["unmapped"],
        "ambiguous_count": statuses["ambiguous"],
        "curated_count": sources["family"],
        "contaminating_decoy_count": sources["decoy"] if sources["family"] else 0,
    }


def main():
    args = parse_args()
    universe_sha256 = verify_universe_checksum(
        args.pre_universe_fasta, args.pre_universe_sha256
    )
    results = [family_row(family) for family in load_generated_families(args.members)]
    results.sort(key=lambda row: row["decoy_percentage"], reverse=True)

    with Path(args.output_csv).open("w", newline="") as csvfile:
        writer = csv.DictWriter(
            csvfile,
            fieldnames=[
                "sample",
                "tool",
                "universe_sha256",
                "family",
                "decoy_count",
                "total_sequences",
                "decoy_percentage",
                "unmapped_count",
                "ambiguous_count",
                "curated_count",
                "contaminating_decoy_count",
            ],
        )
        writer.writeheader()
        for row in results:
            row["sample"] = args.sample
            row["tool"] = args.tool
            row["universe_sha256"] = universe_sha256
            writer.writerow(row)


if __name__ == "__main__":
    main()
