#!/usr/bin/env python3
"""Why a curated family has no match among the final families.

Missed = no final family reaches `match_threshold` in Jaccard similarity. This is stricter than the
scorecard's `family_coverage`, which counts a curated family as soon as one sequence of it is found.

Each missed family gets the first reason that fits:

lost_during_merging: a family matched it before the tool merged families or removed redundant ones.
no_starting_cluster: no initial cluster of the minimum size holds any of its sequences.
split: several final families hold a part of it, a part being one sequence or more.
partly_matched: one final family holds a part of it.
cluster_no_family: its sequences were in a starting cluster, and are in no final family.
unknown: the files that would tell are not given. The first reason needs the families from before
merging, the others need the initial clusters too, since the order decides.
"""

import argparse
import csv
from collections import Counter
from pathlib import Path

from post_common import (
    load_generated_families,
    load_original_families,
    read_starting_clusters,
)

LOST = "lost_during_merging"
UNKNOWN = "unknown"
REASONS = [
    LOST,
    "no_starting_cluster",
    "split",
    "partly_matched",
    "cluster_no_family",
    UNKNOWN,
]
MISSED_FIELDS = [
    "sample",
    "db_layer",
    "family",
    "reason",
    "n_sequences",
    "best_jaccard",
    "best_jaccard_before_merging",
    "n_families_with_a_part",
    "n_found",
    "n_found_before_merging",
]
COUNT_FIELDS = ["n_missed_families", *(f"n_missed_{reason}" for reason in REASONS)]
SUMMARY_FIELDS = ["sample", "db_layer", "n_curated_families", *COUNT_FIELDS]


def parse_args():
    parser = argparse.ArgumentParser(
        description="One reason for each curated family without a match."
    )
    parser.add_argument("--members", required=True, help="Final members.tsv.")
    parser.add_argument("--originals", required=True)
    parser.add_argument(
        "--members_before", help="Optional members_before.tsv of prepare_run.py."
    )
    parser.add_argument(
        "--starting_clusters", help="Optional starting_clusters.tsv of prepare_run.py."
    )
    parser.add_argument("--match_threshold", type=float, required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--summary_output", required=True)
    parser.add_argument("--sample", default="")
    parser.add_argument("--tool", default="")
    return parser.parse_args()


class Families:
    """The families of one step, indexed by sequence."""

    def __init__(self, members_tsv):
        self.sizes = []
        self.holding = {}
        for index, family in enumerate(load_generated_families(members_tsv)):
            self.sizes.append(len(family["members"]))
            for universe_id in family["members"]:
                self.holding.setdefault(universe_id, []).append(index)

    def compare(self, members):
        """Best Jaccard with any family, families that hold a part, and sequences found."""
        shared = Counter()
        for universe_id in members:
            shared.update(self.holding.get(universe_id, ()))
        best = max(
            (n / (len(members) + self.sizes[i] - n) for i, n in shared.items()),
            default=0.0,
        )
        return best, len(shared), len(members & self.holding.keys())


def reason_of(members, n_parts, matched_before, clustered):
    """`matched_before` and `clustered` are None when their file is not given."""
    if matched_before:
        return LOST
    if matched_before is None or clustered is None:
        return UNKNOWN
    if not members & clustered:
        return "no_starting_cluster"
    if n_parts > 1:
        return "split"
    return "partly_matched" if n_parts else "cluster_no_family"


def missed_rows(args, originals, final, before, clustered):
    rows = []
    for original in originals:
        members = original["members"]
        best, n_parts, n_found = final.compare(members)
        if best >= args.match_threshold:
            continue
        best_before, _parts, found_before = (
            before.compare(members) if before else (None, None, None)
        )
        matched_before = before and best_before >= args.match_threshold
        rows.append(
            {
                "sample": args.sample,
                "db_layer": original["db_layer"],
                "family": original["family"],
                "reason": reason_of(members, n_parts, matched_before, clustered),
                "n_sequences": len(members),
                "best_jaccard": f"{best:.6f}",
                "best_jaccard_before_merging": f"{best_before:.6f}" if before else "",
                "n_families_with_a_part": n_parts,
                "n_found": n_found,
                "n_found_before_merging": found_before if before else "",
            }
        )
    return rows


def summary_row(sample, db_layer, n_families, missed, assessed):
    counts = Counter(row["reason"] for row in missed)
    return {
        "sample": sample,
        "db_layer": db_layer,
        "n_curated_families": n_families,
        "n_missed_families": len(missed),
        # Empty, not zero, for a reason that could not be checked.
        **{
            f"n_missed_{reason}": counts[reason] if reason in assessed else ""
            for reason in REASONS
        },
    }


def write_table(path, fieldnames, rows, comment=""):
    with Path(path).open("w", newline="") as handle:
        handle.write(comment)
        writer = csv.DictWriter(handle, fieldnames=fieldnames, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


def main():
    args = parse_args()
    originals = load_original_families(args.originals)
    final = Families(args.members)
    before = Families(args.members_before) if args.members_before else None
    clustered = (
        read_starting_clusters(args.starting_clusters)
        if args.starting_clusters
        else None
    )
    rows = missed_rows(args, originals, final, before, clustered)
    write_table(
        args.output,
        MISSED_FIELDS,
        rows,
        "# curated families of which no final family reaches a Jaccard similarity of "
        f"{args.match_threshold:g}\n",
    )

    assessed = {UNKNOWN}
    if before:
        assessed |= {LOST} if clustered is None else set(REASONS)
    layers = Counter(original["db_layer"] for original in originals)
    write_table(
        args.summary_output,
        SUMMARY_FIELDS,
        [
            summary_row(args.sample, "all", len(originals), rows, assessed),
            *(
                summary_row(
                    args.sample,
                    layer,
                    layers[layer],
                    [row for row in rows if row["db_layer"] == layer],
                    assessed,
                )
                for layer in sorted(layers)
            ),
        ],
    )


if __name__ == "__main__":
    main()
