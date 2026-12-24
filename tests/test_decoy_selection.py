#!/usr/bin/env python3

import gzip
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "bin"))

import sample_decoy_pool  # noqa: E402


class DecoySelectionTest(unittest.TestCase):
    def select(self, pool, diamond, profile, num_decoys):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            (tmp / "pool").write_text("".join(f">{name}\nM{name}\n" for name in pool))
            (tmp / "diamond").write_text(
                "".join(f"{query}\t{subject}\t0.5\t30\n" for query, subject in diamond)
            )
            (tmp / "profile").write_text(
                "".join(f"{name} - pfam_PF1 -\n" for name in profile)
            )
            result = subprocess.run(
                [sys.executable, str(REPO / "bin" / "identify_uniprot_decoys.py")]
                + ["--pool", tmp / "pool", "--diamond_hits", tmp / "diamond"]
                + ["--profile_hits", tmp / "profile", "--num_decoys", str(num_decoys)]
                + ["--output_file", tmp / "out", "--log_file", tmp / "log"],
                capture_output=True,
                text=True,
            )
            if result.returncode:
                return result.stderr
            return [line[1:] for line in (tmp / "out").read_text().splitlines()[::2]]

    def test_relatives_of_a_family_are_left_out(self):
        chosen = self.select("abcd", [("a", "bm0000001"), ("b", "b")], ["c"], 2)
        self.assertEqual(chosen, ["b", "d"])

    def test_one_decoy_per_related_group_whichever_way_the_hit_points(self):
        self.assertEqual(
            self.select("abcd", [("b", "a"), ("c", "d")], [], 2), ["a", "c"]
        )

    def test_a_relative_of_a_family_does_not_block_its_other_relatives(self):
        chosen = self.select("abc", [("a", "bm0000001"), ("a", "b")], [], 2)
        self.assertEqual(chosen, ["b", "c"])

    def test_too_few_unrelated_proteins_fail_with_the_remedy(self):
        self.assertIn("--decoy_pool_factor", self.select("ab", [("a", "b")], [], 2))

    def test_the_swissprot_fasta_may_be_gzipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sprot.fasta.gz"
            path.write_bytes(gzip.compress(b">sp|P1|A_X text\nMK\nV\n"))
            self.assertEqual(
                list(sample_decoy_pool.read_fasta(str(path))), [("sp|P1|A_X", "MKV")]
            )

    def test_the_pool_takes_one_entry_per_swissprot_protein_name(self):
        records = [
            ("sp|P1|CYB_HUMAN", "MA"),
            ("sp|P2|CYB_MOUSE", "MC"),
            ("own_1", "MD"),
        ]
        records += [("own_2", "ME"), ("own_3", "ME")]
        pool = sample_decoy_pool.draw_pool(
            records, 10, sample_decoy_pool.random.Random(1)
        )
        names = {name for name, _ in pool}
        self.assertEqual(len(pool), 3)
        self.assertEqual(len(names & {"sp|P1|CYB_HUMAN", "sp|P2|CYB_MOUSE"}), 1)
        self.assertIn("own_1", names)


if __name__ == "__main__":
    unittest.main()
