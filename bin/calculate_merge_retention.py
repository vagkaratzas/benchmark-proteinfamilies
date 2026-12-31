#!/usr/bin/env python3
"""What merging kept of the families it replaced, and the curated sequences found before it.

Before = the families a tool recruited, before it merged any or removed redundant ones.
After = its final families. A tool that merges recruits the merged family anew and drops the source
families, so a source family whose members do not fit the merged model can disappear.

Source families: one row per family that a merge replaced. A sequence is lost if no final family,
merged or not, holds it. This needs no curated families. Without a table of merges those columns
stay empty; a table with a header only means that nothing merged.
"""

import argparse
import csv
import sys
from pathlib import Path

from post_common import (
    load_generated_families,
    load_original_families,
    merge_of,
    read_merges,
)

SOURCE_FIELDS = [
    "sample",
    "merged_family",
    "source_family",
    "n_before",
    "n_in_merged",
    "n_in_any_final",
]
SUMMARY_FIELDS = [
    "sequence_coverage_before_merging",
    "sequence_coverage_before_merging_recovered_universe_ids",
    "sequence_coverage_lost",
    "n_family_merges",
    "n_source_families",
    "n_source_families_below_half",
    "n_source_sequences_lost",
]


def parse_args():
    parser = argparse.ArgumentParser(
        description="Members kept after merging, and curated sequences found before it."
    )
    parser.add_argument("--members", required=True, help="Final members.tsv.")
    parser.add_argument(
        "--members_before", required=True, help="members_before.tsv of prepare_run.py."
    )
    parser.add_argument("--originals", required=True)
    parser.add_argument("--merged_families", help="Optional table of merges.")
    parser.add_argument("--sources_output", required=True)
    parser.add_argument("--summary_output", required=True)
    parser.add_argument("--sample", default="")
    parser.add_argument("--tool", default="")
    return parser.parse_args()


def all_members(families):
    return set().union(*(family["members"] for family in families))


def source_rows(sample, merges, before, final, kept):
    """One row per source family, and the sequences of them that no final family holds."""
    members_before = {family["family"]: family["members"] for family in before}
    merged_members = {}
    for family in final:
        merged = merge_of(family["family"], merges)
        if merged is not None:
            merged_members.setdefault(merged, set()).update(family["members"])
    rows, lost = [], set()
    for merged, sources in merges.items():
        if merged not in merged_members:
            print(
                f"Warning: merged family {merged} is not among the final families",
                file=sys.stderr,
            )
        for source in sources:
            members = members_before[source]
            lost |= members - kept
            rows.append(
                {
                    "sample": sample,
                    "merged_family": merged,
                    "source_family": source,
                    "n_before": len(members),
                    "n_in_merged": len(members & merged_members[merged])
                    if merged in merged_members
                    else "",
                    "n_in_any_final": len(members & kept),
                }
            )
    return rows, lost


def write_rows(path, fieldnames, rows, comment=""):
    with Path(path).open("w", newline="") as handle:
        handle.write(comment)
        writer = csv.DictWriter(handle, fieldnames=fieldnames, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


def main():
    args = parse_args()
    before = load_generated_families(args.members_before)
    final = load_generated_families(args.members)
    curated = all_members(load_original_families(args.originals))
    kept = all_members(final)
    n_before = len(curated & all_members(before))
    total = max(len(curated), 1)
    summary = {
        "sequence_coverage_before_merging": f"{n_before / total:.6f}",
        "sequence_coverage_before_merging_recovered_universe_ids": n_before,
        "sequence_coverage_lost": f"{(n_before - len(curated & kept)) / total:.6f}",
    }
    if args.merged_families:
        merges = read_merges(args.merged_families)
        rows, lost = source_rows(args.sample, merges, before, final, kept)
        summary |= {
            "n_family_merges": len(merges),
            "n_source_families": len(rows),
            "n_source_families_below_half": sum(
                row["n_in_any_final"] < row["n_before"] / 2 for row in rows
            ),
            "n_source_sequences_lost": len(lost),
        }
        write_rows(
            args.sources_output,
            SOURCE_FIELDS,
            rows,
            "# universe_ids of each source family: before merging, in the families built from the "
            "merge, and in any final family\n",
        )
    write_rows(args.summary_output, SUMMARY_FIELDS, [summary])


if __name__ == "__main__":
    main()
