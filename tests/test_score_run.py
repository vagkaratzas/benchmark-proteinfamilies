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
