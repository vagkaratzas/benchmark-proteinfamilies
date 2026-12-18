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


if __name__ == "__main__":
    unittest.main()
