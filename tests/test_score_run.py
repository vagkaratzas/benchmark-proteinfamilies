#!/usr/bin/env python3

import csv
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "assets" / "fixtures" / "universe"
sys.path.insert(0, str(REPO / "bin"))

from compute_scorecard import parse_weights  # noqa: E402


def read_table(path, delimiter="\t"):
    with path.open(newline="") as handle:
        lines = (line for line in handle if not line.startswith("#"))
        return list(csv.DictReader(lines, delimiter=delimiter))


class ScoreRunTest(unittest.TestCase):
    def setUp(self):
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        self.tmp = Path(tmpdir.name)
        self.msas = self.tmp / "tool"
        self.msas.mkdir()
        self.before = self.tmp / "before"
        self.before.mkdir()

    def write_families(self, folder, families, extension=".faa"):
        for family, ids in families.items():
            (folder / f"{family}{extension}").write_text(
                # Only its sequence tells X from X_1_2.
                "".join(
                    f">{raw_id}\n{'MGGG' if raw_id == 'X' else 'MA'}\n"
                    for raw_id in ids
                )
            )

    def write_merges(self, merges):
        table = self.tmp / "merged_families.tsv"
        lines = [f"{merged}\t{','.join(names)}\n" for merged, names in merges.items()]
        table.write_text("merged_family\tmembers\n" + "".join(lines))
        return table

    def score(self, *args):
        cwd = Path(tempfile.mkdtemp(dir=self.tmp))
        result = subprocess.run(
            [
                sys.executable,
                str(REPO / "bin" / "score_run.py"),
                *("--msas", self.msas, "--sample", "run", "--tool", "unit"),
                *("--original_base_dir", FIXTURE / "sampled_fasta"),
                *("--metadata", FIXTURE / "sampled_metadata.csv"),
                *("--id_registry", FIXTURE / "id_registry.tsv"),
                *("--pre_universe_fasta", FIXTURE / "combined_decoy.faa"),
                *("--pre_universe_sha256", FIXTURE / "universe.sha256"),
                *("--match_threshold", "0.5", "--association_threshold", "0.1"),
                *("--min_intersection_size", "1"),
                *("--max_unmapped_fraction", "0.5"),
                *("--max_ambiguous_fraction", "0.01"),
                *args,
            ],
            cwd=cwd,
            text=True,
            capture_output=True,
        )
        return result, cwd

    def test_decoys_beside_curated_sequences_are_told_from_decoy_only_families(self):
        decoy = "sp_P12345_NAME"
        families = {
            # Two regions of one decoy are two rows.
            "mixed": ["1814953751", f"{decoy}/1-2", f"{decoy}/3-4"],
            "decoys": [decoy],
            "curated": ["711279214"],
            "stranger": [decoy, "nope"],
            "empty": [],
        }
        for family, ids in families.items():
            (self.msas / f"{family}.faa").write_text(
                "".join(f">{raw_id}\nMA\n" for raw_id in ids)
            )
        result, out = self.score()
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = read_table(out / "reproducibility_stats" / "decoy_stats.csv", ",")
        columns = ("decoy_count", "curated_count", "contaminating_decoy_count")
        self.assertEqual(
            {row["family"]: tuple(int(row[name]) for name in columns) for row in rows},
            {
                "mixed": (2, 1, 2),
                "decoys": (1, 0, 0),
                "curated": (0, 1, 0),
                "stranger": (1, 0, 0),
                "empty": (0, 0, 0),
            },
        )
        # A file without records is still a generated family.
        summary = read_table(out / "split_merge" / "split_merge_summary.tsv")
        self.assertEqual(summary[0]["n_spurious"], "3")

    def test_cluster_members_are_listed_in_one_order(self):
        ids = ["1814953751", "711279214", "1446399400", "2632373804"]
        originals, clustering = self.tmp / "originals.tsv", self.tmp / "clusters.tsv"
        originals.write_text(
            "db_layer\tfamily\tuniverse_id\tparent_id\tungapped_len\tin_input_fasta\n"
            + "".join(f"pfam\tPF1\t{uid}\t-\t4\t\n" for uid in ids)
        )
        clustering.write_text("".join(f"{uid}\t{uid}\n" for uid in ids))
        members = self.tmp / "members.tsv"
        members.write_text(
            "file\traw_id\tstatus\tuniverse_id\tsource_type\tcandidates\n"
        )
        for seed in "123":
            subprocess.run(
                [
                    sys.executable,
                    str(REPO / "bin" / "investigate_matched_originals.py"),
                    *("--members", members, "--originals", originals),
                    *("--cluster_file", clustering),
                    *("--metadata", FIXTURE / "sampled_metadata.csv"),
                    *("--id_registry", FIXTURE / "id_registry.tsv"),
                    *("--pre_universe_fasta", FIXTURE / "combined_decoy.faa"),
                    *("--pre_universe_sha256", FIXTURE / "universe.sha256"),
                ],
                cwd=self.tmp,
                env={**os.environ, "PYTHONHASHSEED": seed},
                check=True,
            )
            log = (self.tmp / "all_clusters.txt").read_text()
            self.assertIn(f"[{', '.join(sorted(ids))}]", log)

    def test_a_clustering_line_with_one_column_is_named(self):
        (self.msas / "a.faa").write_text(">1814953751\nMAAA\n")
        clustering = self.tmp / "clustering.tsv"
        clustering.write_text("1814953751\t1814953751\n711279214\n")
        result, _out = self.score("--clustering_tsv", clustering)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("clustering_tsv line 2 needs two columns", result.stderr)

    # Two merges: t_1_2 loses one decoy, t_3_4 all of t_3. PF99998 is 711279214 and 1446399400.
    SOURCES = {
        "t_1": ["1814953751/1-2"],
        "t_2": ["711279214", "tr_Q8ZZZ9_DECOY"],
        "t_3": ["1446399400", "2632373804", "sp_P12345_NAME"],
        "t_4": ["X"],
        "t_5": ["Q9X1J3/1-250"],
    }
    MERGES = {"t_1_2": ["t_1", "t_2"], "t_3_4": ["t_3", "t_4"]}

    def test_a_merge_that_keeps_its_members_and_one_that_loses_a_source_family(self):
        self.write_families(self.before, self.SOURCES, ".faa")
        final = {"t_1_2": ["1814953751", "711279214"], "t_3_4": ["X"]}
        self.write_families(self.msas, final | {"t_5": self.SOURCES["t_5"]})
        result, out = self.score(
            *("--families_before", self.before),
            *("--merged_families", self.write_merges(self.MERGES)),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = read_table(out / "merging" / "source_families.tsv")
        columns = ("merged_family", "n_before", "n_in_merged", "n_in_any_final")
        self.assertEqual(
            {
                row["source_family"]: tuple(row[name] for name in columns)
                for row in rows
            },
            {
                "t_1": ("t_1_2", "1", "1", "1"),
                # Exactly half is not below half.
                "t_2": ("t_1_2", "2", "1", "1"),
                "t_3": ("t_3_4", "3", "0", "0"),
                "t_4": ("t_3_4", "1", "1", "1"),
            },
        )
        scorecard = read_table(out / "scorecard" / "scorecard.tsv")[0]
        expected = {
            # All 6 curated sequences before, 4 after; the other two lost sequences are decoys.
            "sequence_coverage_before_merging": "1.000000",
            "sequence_coverage": "0.666667",
            "sequence_coverage_lost": "0.333333",
            "n_family_merges": "2",
            "n_source_families": "4",
            "n_source_families_below_half": "1",
            "n_source_sequences_lost": "4",
        }
        self.assertEqual({name: scorecard[name] for name in expected}, expected)
        by_layer = {
            row["db"]: (row["matched_before_merging"], row["percentage_points_lost"])
            for row in read_table(out / "db_coverage" / "sequence_coverage.txt")
        }
        self.assertEqual(by_layer, {"panther": ("1", "0.00"), "pfam": ("5", "40.00")})

    def test_rebuilt_families_among_those_before_merging_are_left_out(self):
        # As nf-core/proteinfamilies `iterative` publishes them: t_3_4 became two families, and
        # t_1_2_1 would make 1446399400 look found before merging.
        rebuilt = {
            "t_1_2_1": ["1446399400"],
            "t_3_4_1": ["X"],
            "t_3_4_2": ["tr_Q8ZZZ9_DECOY"],
        }
        sources = {**self.SOURCES, "t_3": ["2632373804"]}
        self.write_families(self.before, sources | rebuilt)
        self.write_families(self.msas, rebuilt)
        result, out = self.score(
            *("--families_before", self.before),
            *("--merged_families", self.write_merges(self.MERGES)),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        scorecard = read_table(out / "scorecard" / "scorecard.tsv")[0]
        name = "sequence_coverage_before_merging_recovered_universe_ids"
        self.assertEqual(scorecard[name], "5")
        in_merged = {
            row["source_family"]: row["n_in_merged"]
            for row in read_table(out / "merging" / "source_families.tsv")
        }
        self.assertEqual(in_merged, {"t_1": "0", "t_2": "0", "t_3": "0", "t_4": "1"})

    def test_what_a_row_does_not_give_stays_empty(self):
        self.write_families(self.msas, self.SOURCES)
        self.write_families(self.before, self.SOURCES)
        name, count = "sequence_coverage_before_merging", "n_source_sequences_lost"
        before = ("--families_before", self.before)
        no_merge = ("--merged_families", self.write_merges({}))
        for args, expected in (
            ((), ("", "")),
            (before, ("1.000000", "")),
            ((*before, *no_merge), ("1.000000", "0")),
        ):
            with self.subTest(args):
                result, out = self.score(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                row = read_table(out / "scorecard" / "scorecard.tsv")[0]
                self.assertEqual((row[name], row[count]), expected)
                self.assertEqual((out / "merging").exists(), bool(args))

    def test_the_wrong_folder_or_table_fails_the_row(self):
        self.write_families(self.msas, {"t_1_2": ["X"]})
        self.write_families(self.before, {"t_1": ["X"]})
        merges = self.write_merges({"t_1_2": ["t_1", "t_2"]})
        no_header = self.tmp / "no_header.tsv"
        no_header.write_text("t_1_2\tt_1,t_2\n")
        for table, message in (
            (merges, "members are not in it: t_2"),
            (no_header, "needs a header"),
        ):
            with self.subTest(message):
                result, _out = self.score(
                    *("--families_before", self.before, "--merged_families", table)
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
        self.write_families(self.before, {"t_2": ["nope", "nada", "nil"]})
        result, _out = self.score(
            *("--families_before", self.before, "--merged_families", merges)
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("families_before_merging: unmapped_fraction 0.75", result.stderr)

    def test_initial_clusters_of_the_minimum_size_start_a_family(self):
        self.write_families(self.msas, {"f": ["Q9X1J3/1-250"]})
        self.write_families(self.before, {"f": ["Q9X1J3/1-250"]})
        clustering = self.tmp / "clusters.tsv"
        # Quoted whole headers, as MMseqs2 writes them; PF99998's cluster has two members, one twice.
        clustering.write_text(
            '"711279214"\t"711279214"\n"711279214"\t"1446399400 a description"\n'
            '"711279214"\t"1446399400 a description"\n"Q9X1J3"\t"Q9X1J3"\n'
        )
        args = ("--families_before", self.before, "--initial_clustering", clustering)
        for size, reason in ((2, "cluster_no_family"), (3, "no_starting_cluster")):
            with self.subTest(size):
                result, out = self.score(*args, "--min_cluster_size", str(size))
                self.assertEqual(result.returncode, 0, result.stderr)
                missed = read_table(out / "missed_families" / "missed_families.tsv")
                reasons = {row["family"]: row["reason"] for row in missed}
                self.assertEqual(reasons["PF99998"], reason)
                scorecard = read_table(out / "scorecard" / "scorecard.tsv")[0]
                self.assertEqual(scorecard["n_missed_families"], str(len(missed)))
                self.assertEqual(scorecard["n_missed_unknown"], "0")
        for text, message in (
            ("711279214 1446399400\n", "initial_clustering line 1 needs two columns"),
            ("nope\tnada\n", "initial_clustering: unmapped_fraction 1.0"),
            ("", "initial_clustering: no clusters"),
        ):
            with self.subTest(message):
                clustering.write_text(text)
                result, _out = self.score(*args, "--min_cluster_size", "3")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)


class ScorecardWeightsTest(unittest.TestCase):
    def test_weights_that_leave_the_composite_scale_are_rejected(self):
        for weights in ('{"mean_f1": 2, "family_coverage": -1}', '{"mean_f1": NaN}'):
            with self.subTest(weights), self.assertRaisesRegex(ValueError, "0 or more"):
                parse_weights(weights)

    def test_a_partial_set_leaves_the_others_out(self):
        weights = parse_weights("[mean_f1:2, family_coverage:0]")
        self.assertEqual(weights["mean_f1"], 2)
        self.assertEqual(sum(weights.values()), 2)


if __name__ == "__main__":
    unittest.main()
