#!/usr/bin/env python3

import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]


def write_table(path, header, rows):
    path.write_text("".join("\t".join(row) + "\n" for row in [header, *rows]))
    return path


def read_table(path):
    with path.open(newline="") as handle:
        lines = (line for line in handle if not line.startswith("#"))
        return list(csv.DictReader(lines, delimiter="\t"))


class AnalyzeMissedFamiliesTest(unittest.TestCase):
    # One letter per sequence; capitals are decoys or members of no curated family.
    CURATED = {
        ("pfam", "matched"): "ab",
        ("pfam", "lost"): "cdef",
        ("pfam", "no_cluster"): "gh",
        ("ncbifam", "split"): "ijklmn",
        ("ncbifam", "partly"): "opqrs",
        ("ncbifam", "no_family"): "tuv",
        ("ncbifam", "diluted"): "wx",
    }
    # `lost` also has no starting cluster, and `no_cluster` a part in a final family: the first
    # reason that fits counts.
    BEFORE = {
        "b1": "ab",
        "b2": "cde",
        "b3": "ij",
        "b4": "kl",
        "b5": "op",
        "b6": "wxABC",
    }
    FINAL = {"f1": "ab", "f2": "cg", "f3": "ij", "f4": "kl", "f5": "op", "f6": "wxABC"}
    CLUSTERED = "abijkoptw"

    def setUp(self):
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        self.tmp = Path(tmpdir.name)
        self.originals = write_table(
            self.tmp / "originals.tsv",
            ["db_layer", "family", "universe_id"],
            [[*key, uid] for key, uids in self.CURATED.items() for uid in uids],
        )
        self.final = self.members("final.tsv", self.FINAL)
        self.before = self.members("before.tsv", self.BEFORE)
        self.clusters = write_table(
            self.tmp / "clusters.tsv",
            ["cluster", "universe_id"],
            [["c", uid] for uid in self.CLUSTERED],
        )

    def members(self, name, families):
        return write_table(
            self.tmp / name,
            ["file", "raw_id", "status", "universe_id"],
            [
                [f"{family}.faa", uid, "resolved", uid]
                for family, uids in families.items()
                for uid in uids
            ],
        )

    def analyze(self, *args):
        output, summary = self.tmp / "missed.tsv", self.tmp / "summary.tsv"
        subprocess.run(
            [
                sys.executable,
                str(REPO / "bin" / "analyze_missed_families.py"),
                *("--members", self.final, "--originals", self.originals),
                *("--match_threshold", "0.5", "--sample", "run"),
                *("--output", output, "--summary_output", summary),
                *args,
            ],
            check=True,
        )
        return (
            {row["family"]: row for row in read_table(output)},
            {row["db_layer"]: row for row in read_table(summary)},
        )

    def test_each_missed_family_gets_the_first_reason_that_fits(self):
        missed, summary = self.analyze(
            *("--members_before", self.before, "--starting_clusters", self.clusters)
        )
        self.assertEqual(
            {family: row["reason"] for family, row in missed.items()},
            {
                "lost": "lost_during_merging",
                "no_cluster": "no_starting_cluster",
                "split": "split",
                "partly": "partly_matched",
                "no_family": "cluster_no_family",
                # Whole, but in a family with more strangers than members.
                "diluted": "partly_matched",
            },
        )
        columns = [
            *("n_sequences", "best_jaccard", "best_jaccard_before_merging"),
            *("n_families_with_a_part", "n_found", "n_found_before_merging"),
        ]
        self.assertEqual(
            [missed["lost"][name] for name in columns],
            ["4", "0.200000", "0.750000", "1", "1", "3"],
        )
        self.assertEqual(
            [missed["split"][name] for name in columns],
            ["6", "0.333333", "0.333333", "2", "4", "4"],
        )
        counts = {layer: list(row.values())[2:] for layer, row in summary.items()}
        self.assertEqual(
            counts,
            {
                "all": ["7", "6", "1", "1", "1", "2", "1", "0"],
                "ncbifam": ["4", "4", "0", "0", "1", "2", "1", "0"],
                "pfam": ["3", "2", "1", "1", "0", "0", "0", "0"],
            },
        )

    def test_without_the_files_the_reason_is_unknown(self):
        for args, reasons, counts in (
            ((), {"unknown"}, ["6", "", "", "", "", "", "6"]),
            (
                ("--starting_clusters", self.clusters),
                {"unknown"},
                ["6", "", "", "", "", "", "6"],
            ),
            (
                ("--members_before", self.before),
                {"unknown", "lost_during_merging"},
                ["6", "1", "", "", "", "", "5"],
            ),
        ):
            with self.subTest(args):
                missed, summary = self.analyze(*args)
                self.assertEqual({row["reason"] for row in missed.values()}, reasons)
                self.assertEqual(list(summary["all"].values())[3:], counts)

    def test_a_family_at_the_threshold_is_matched(self):
        self.final = self.members("final.tsv", {"f": "abYZ", "g": "ghijklmnopqrstuvwx"})
        missed, _summary = self.analyze()
        self.assertNotIn("matched", missed)


if __name__ == "__main__":
    unittest.main()
