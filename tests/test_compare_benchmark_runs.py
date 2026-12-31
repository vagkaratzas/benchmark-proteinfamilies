#!/usr/bin/env python3

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "bin"))

import matplotlib  # noqa: E402

matplotlib.use("Agg")

import compare_benchmark_runs as cbr  # noqa: E402


FAMILIES = [("pfam", "PF1"), ("pfam", "PF2"), ("panther", "PTHR1")]


def metric(sample, family, f1, db_layer="pfam"):
    return {
        "sample": sample,
        "db_layer": db_layer,
        "original_family": family,
        "f1": f1,
        "jaccard": f1,
    }


def curated(found):
    """Rows of curated_sequences.tsv: PF1 has members 1 to 6, PF2 has 6 and 7, PTHR1 has 8."""
    members = {"PF1": range(1, 7), "PF2": (6, 7), "PTHR1": (8,)}
    return [
        {
            "sample": sample,
            "db_layer": db_layer,
            "family": family,
            "universe_id": f"bm{number}",
            "found": str(int(number in numbers)),
        }
        for sample, numbers in found.items()
        for db_layer, family in FAMILIES
        for number in members[family]
    ]


class PairedComparisonTest(unittest.TestCase):
    def rows(self):
        metrics = [
            metric("a", "PF1", "0.900000"),
            metric("a", "PF1", "0.200000"),  # a second, worse match of PF1
            metric("a", "PF2", "0.510000"),
            metric("b", "PF1", "0.400000"),
            metric("b", "PF2", "0.500000"),
            metric("b", "PTHR1", "0.600000", "panther"),  # missed by a
        ]
        return cbr.paired_rows(
            ["a", "b"], metrics, FAMILIES, curated({"a": (), "b": ()})
        )

    def test_best_match_counts_and_a_missed_family_is_zero(self):
        overall, panther, pfam = self.rows()
        self.assertEqual(overall["db_layer"], "all")
        self.assertEqual(overall["mean_best_f1_a"], "0.470000")
        self.assertEqual(overall["mean_best_f1_b"], "0.500000")
        self.assertEqual(overall["mean_difference"], "-0.030000")
        self.assertEqual((panther["n_families"], panther["n_a_worse"]), (1, 1))
        self.assertEqual(panther["ci95_low"], "-0.600000")
        self.assertEqual(pfam["mean_difference"], "0.255000")

    def test_a_difference_of_the_margin_is_within_it(self):
        # 0.51 - 0.50 is 0.010000000000000009 in floating point.
        overall = self.rows()[0]
        counts = [overall[f"n_{name}"] for name in ("a_better", "a_worse")]
        self.assertEqual(counts + [overall["n_within_margin"]], [1, 1, 1])

    def test_the_interval_is_the_same_every_time_and_holds_the_mean(self):
        self.assertEqual(self.rows(), self.rows())
        for row in self.rows():
            low, mean, high = (
                float(row[name])
                for name in ("ci95_low", "mean_difference", "ci95_high")
            )
            self.assertTrue(low <= mean <= high, row)

    def test_one_run_has_no_pair(self):
        rows = cbr.paired_rows(["a"], [], FAMILIES, curated({"a": (1,)}))
        self.assertEqual(rows, [])

    def test_a_better_f1_shows_the_sequences_it_lost(self):
        # Run a matches PF1 better, but holds 2 of the 6 members that b found in two families.
        metrics = [metric("a", "PF1", "0.600000"), metric("b", "PF1", "0.500000")]
        found = {"a": (1, 6, 8), "b": (1, 2, 3, 4, 5, 6, 7)}
        overall, panther, pfam = cbr.paired_rows(
            ["a", "b"], metrics, FAMILIES, curated(found)
        )
        self.assertGreater(float(overall["mean_difference"]), 0)
        self.assertEqual(overall["sequence_coverage_difference"], "-0.500000")
        # bm6 is in PF1 and PF2, and counts once.
        shared = ("n_sequences_both", "n_sequences_only_a", "n_sequences_only_b")
        self.assertEqual([overall[name] for name in shared], [2, 1, 5])
        self.assertEqual([pfam[name] for name in shared], [2, 0, 5])
        self.assertEqual([panther[name] for name in shared], [0, 1, 0])
        # PF1 keeps 2 of 6; PF2 keeps 1 of 2, which is not less than half.
        self.assertEqual(overall["n_families_a_loses_half"], 1)
        self.assertEqual(overall["n_families_b_loses_half"], 1)
        self.assertEqual(pfam["n_families_b_loses_half"], 0)

    def test_the_report_table_names_each_pair_once_and_stays_small(self):
        samples = [f"run{number:02}" for number in range(20)]
        rows = cbr.paired_rows(
            samples, [], FAMILIES, curated({name: (1,) for name in samples})
        )
        with tempfile.TemporaryDirectory() as folder:
            table = Path(folder) / "paired_mqc.csv"
            for keep, expected in ((rows, 19), (rows[:3], 3)):
                cbr.write_paired_mqc(table, keep)
                names = [line.split(",")[0] for line in table.read_text().splitlines()]
                self.assertEqual(names[:2], ["comparison", "run00 vs run01"])
                self.assertEqual(len(set(names)), expected + 1)


class PlotTest(unittest.TestCase):
    def labels(self, plot, rows, samples):
        with (
            mock.patch.object(cbr.plt, "close"),
            mock.patch("matplotlib.figure.Figure.savefig"),
        ):
            plot(rows, "unused.png", samples)
            figure = cbr.plt.gcf()
        self.addCleanup(cbr.plt.close, figure)
        return figure, [label.get_text() for label in figure.axes[0].get_xticklabels()]

    def test_runs_of_one_tool_are_not_added_up(self):
        rows = [
            {"sample": name, "tool": "t", "db": "pfam", "matched": "10"}
            for name in "ab"
        ]
        figure, labels = self.labels(cbr.plot_db_coverage, rows, ["b", "a"])
        self.assertEqual(labels, ["b", "a"])
        self.assertEqual([bar.get_height() for bar in figure.axes[0].patches], [10, 10])

    def test_every_run_has_a_box_and_a_wide_sweep_still_fits_an_image(self):
        samples = [f"run{number}" for number in range(300)]
        rows = [metric(name, "PF1", "0.5") for name in samples[1:]]
        figure, labels = self.labels(cbr.plot_f1_jaccard, rows, samples)
        self.assertEqual(labels, samples)
        self.assertLess(figure.get_figwidth() * 150, 2**16)


if __name__ == "__main__":
    unittest.main()
