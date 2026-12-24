#!/usr/bin/env python3
"""Split a tool's sequences into curated originals, decoys, and unknowns.

Classification comes from the PRE registry's `source_type`, so "unknown" means genuinely
unresolvable -- a sequence the tool emitted that maps to nothing PRE put in the universe. A
non-zero unknown count is a signal that ID resolution is drifting, not a routine outcome.
"""

import argparse
import csv
from pathlib import Path

from benchmark_ids import load_registry
from post_common import (
    load_generated_families,
    verify_universe_checksum,
    write_rejected,
)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Count original and decoy sequence matches."
    )
    parser.add_argument(
        "--members", required=True, help="members.tsv of prepare_run.py."
    )
    parser.add_argument("--id_registry", required=True)
    parser.add_argument("--pre_universe_fasta", required=True)
    parser.add_argument("--pre_universe_sha256", required=True)
    parser.add_argument("--output_prefix", default="sequence")
    parser.add_argument("--sample", default="")
    parser.add_argument("--tool", default="")
    return parser.parse_args()


def write_counts_file(path, counts, universe_sha256, sample, tool):
    with Path(path).open("w", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(["sample", "tool", "universe_sha256", "universe_id", "count"])
        for universe_id, count in sorted(
            counts.items(), key=lambda item: (-item[1], item[0])
        ):
            writer.writerow([sample, tool, universe_sha256, universe_id, count])


def write_summary(
    path,
    original_count,
    decoy_count,
    unknown,
    universe_sha256,
    sample,
    tool,
):
    original_found = sum(1 for count in original_count.values() if count > 0)
    decoy_found = sum(1 for count in decoy_count.values() if count > 0)
    total_original_matches = sum(original_count.values())
    total_decoy_matches = sum(decoy_count.values())

    with Path(path).open("w", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "sample",
                "tool",
                "universe_sha256",
                "total_original_matches",
                "total_decoy_matches",
                "total_unknown_sequences",
                "unique_original_found",
                "unique_original_total",
                "unique_decoy_found",
                "unique_decoy_total",
            ],
            delimiter="\t",
        )
        writer.writeheader()
        writer.writerow(
            {
                "sample": sample,
                "tool": tool,
                "universe_sha256": universe_sha256,
                "total_original_matches": total_original_matches,
                "total_decoy_matches": total_decoy_matches,
                "total_unknown_sequences": len(unknown),
                "unique_original_found": original_found,
                "unique_original_total": len(original_count),
                "unique_decoy_found": decoy_found,
                "unique_decoy_total": len(decoy_count),
            }
        )


def main():
    args = parse_args()
    universe_sha256 = verify_universe_checksum(
        args.pre_universe_fasta, args.pre_universe_sha256
    )
    counts = {"family": {}, "decoy": {}}
    registry = load_registry(args.id_registry, args.pre_universe_fasta)
    for universe_id, row in registry.rows.items():
        if row.get("source_type") in counts:
            counts[row["source_type"]][universe_id] = 0
    original_count, decoy_count = counts["family"], counts["decoy"]

    unknown = []
    for family in load_generated_families(args.members):
        for row in family["rows"]:
            if not row["universe_id"]:
                unknown.append(
                    {
                        "raw_id": row["raw_id"],
                        "candidates": row["candidates"],
                        "reason": f"{family['file']}:{row['status']}",
                    }
                )
            elif row["source_type"] in counts:
                counts[row["source_type"]][row["universe_id"]] += 1

    prefix = args.output_prefix
    write_counts_file(
        f"{prefix}_original_counts.txt",
        original_count,
        universe_sha256,
        args.sample,
        args.tool,
    )
    write_counts_file(
        f"{prefix}_decoy_counts.txt",
        decoy_count,
        universe_sha256,
        args.sample,
        args.tool,
    )
    write_summary(
        f"{prefix}_summary.txt",
        original_count,
        decoy_count,
        unknown,
        universe_sha256,
        args.sample,
        args.tool,
    )
    write_rejected(f"{prefix}_unknown_sequences.txt", unknown)


if __name__ == "__main__":
    main()
