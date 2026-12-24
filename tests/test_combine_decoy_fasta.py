#!/usr/bin/env python3

import sys
import tempfile
import unittest
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))

import combine_decoy_fasta  # noqa: E402


def family_row(universe_id, source_id, seq, source_type="family"):
    return {
        **combine_decoy_fasta.decoy_registry_row(universe_id, source_id, seq),
        "parent_id": source_id,
        "source_type": source_type,
        "db_layer": "pfam",
        "family": "PF00001",
    }


class CombineDecoyFastaTest(unittest.TestCase):
    def combine(self, families, rows, decoys):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            for name, records in (("families", families), ("decoys", decoys)):
                text = "".join(f">{uid}\n{seq}\n" for uid, seq in records)
                (tmp / name).write_text(text)
            combine_decoy_fasta.write_registry(
                tmp / "registry", ["# registry_version=2"], rows
            )
            combine_decoy_fasta.combine_fastas(
                tmp / "families",
                tmp / "decoys",
                tmp / "universe",
                tmp / "registry",
                tmp / "out_registry",
                tmp / "sha256",
                tmp / "log",
            )
            _, out_rows = combine_decoy_fasta.read_registry(tmp / "out_registry")
            return [(row["universe_id"], row["source_id"]) for row in out_rows]

    def test_a_registry_that_does_not_describe_the_family_fasta_fails(self):
        families = [("bm0000001", "MAAA"), ("bm0000002", "MCCC")]
        first = family_row("bm0000001", "fam_a", "MAAA")
        for second in (
            family_row("bm0000002", "other", "MCCC", source_type="decoy"),
            family_row("bm0000002", "other", "MDDD"),
        ):
            with self.assertRaisesRegex(ValueError, "bm0000002"):
                self.combine(families, [first, second], [("sp|P1|X", "MEEE")])

    def test_one_id_with_two_sequences_fails(self):
        rows = [family_row("bm0000001", "fam_a", "MAAA")]
        decoys = [("sp|P1|X", "MEEE")]
        with self.assertRaisesRegex(ValueError, "without a family row"):
            self.combine([("bm0000001", "MAAA"), ("bm0000001", "MCCC")], rows, decoys)
        with self.assertRaisesRegex(ValueError, "Repeated universe_id"):
            self.combine([("bm0000001", "MAAA")], rows * 2, decoys)

    def test_a_decoy_equal_to_a_family_record_is_dropped_not_a_parent_leak(self):
        rows = self.combine(
            [("bm0000001", "MAAA")],
            [family_row("bm0000001", "A_B", "MAAA")],
            [("A.B", "MAAA"), ("sp|P1|X", "MEEE")],
        )
        self.assertEqual(rows, [("bm0000001", "A_B"), ("bm0000002", "sp_P1_X")])

    def test_a_decoy_equal_to_either_family_record_of_one_id_is_dropped(self):
        rows = self.combine(
            [("bm0000001", "MAAA"), ("bm0000002", "MCCC")],
            [
                family_row("bm0000001", "A_B", "MAAA"),
                family_row("bm0000002", "A_B", "MCCC"),
            ],
            [("A.B", "MAAA"), ("sp|P1|X", "MEEE")],
        )
        self.assertEqual(rows[2:], [("bm0000003", "sp_P1_X")])

    def test_a_decoy_with_a_family_sequence_under_another_id_is_dropped(self):
        row = {**family_row("bm0000001", "P22222/1-4", "MAAA"), "parent_id": "P22222"}
        rows = self.combine(
            [("bm0000001", "MAAA")],
            [row],
            [("sp|P22222|FAM", "MAAA"), ("sp|P1|X", "MEEE")],
        )
        self.assertEqual(rows, [("bm0000001", "P22222/1-4"), ("bm0000002", "sp_P1_X")])

    def test_a_decoy_of_a_family_parent_still_fails(self):
        with self.assertRaisesRegex(ValueError, "parent_id overlaps"):
            self.combine(
                [("bm0000001", "MAAA")],
                [family_row("bm0000001", "A_B", "MAAA")],
                [("A_B/1-4", "MEEE")],
            )


if __name__ == "__main__":
    unittest.main()
