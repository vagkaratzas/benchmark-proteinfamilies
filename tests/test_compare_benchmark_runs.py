#!/usr/bin/env python3

import sys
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
        return cbr.paired_rows(["a", "b"], metrics, FAMILIES)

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
        self.assertEqual(cbr.paired_rows(["a"], [], FAMILIES), [])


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
