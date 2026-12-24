import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "bin"))

import prepare_benchmark_fasta  # noqa: E402


class RepeatedHeaderTest(unittest.TestCase):
    def test_two_files_that_disagree_fail_in_either_order(self):
        records = [("a.SEED", "MKV"), ("b.SEED", "MKV"), ("b.SEED", "MKVLL")]
        for ordered in (records, records[1:] + records[:1]):
            seen = {}
            with self.assertRaisesRegex(ValueError, "two different sequences"):
                for file, seq in ordered:
                    prepare_benchmark_fasta.check_id_collision(seen, "WP_1", seq, file)

    def test_two_sequences_under_one_header_of_a_family_keep_their_own_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "ncbifam").mkdir()
            (tmp / "ncbifam/NF000001.1.SEED").write_text(
                ">sp|P1.1|A_B\nMKVLA\n>WP_1.1\nMKV--\n>sp|P1.1|A_B\nMKVL-\n>WP_1.1\nMKV..\n"
            )
            (tmp / "sampled.csv").write_text(
                "interpro_id,protein_count,db,dbkey\nIPR000001,4,NCBIFAM,NF000001\n"
            )
            subprocess.run(
                [sys.executable, REPO / "bin/prepare_benchmark_fasta.py"]
                + ["--metadata_file", "sampled.csv", "--db", "ncbifam=ncbifam"]
                + ["--output_folder", "sampled_fasta", "--combined_fasta", "all.faa"]
                + ["--updated_metadata_file", "updated.csv"]
                + ["--id_registry", "registry.tsv", "--combined_db_sha256", "sha256"],
                cwd=tmp,
                check=True,
            )
            lines = (tmp / "registry.tsv").read_text().splitlines()
            rows = csv.DictReader(
                [line for line in lines if line[0] != "#"], delimiter="\t"
            )
            self.assertEqual(
                [(r["universe_id"], r["source_id"], r["ungapped_len"]) for r in rows],
                [
                    ("bm0000001", "WP_1_1", "3"),
                    ("bm0000002", "sp_P1_1_A_B", "4"),
                    ("bm0000003", "sp_P1_1_A_B", "5"),
                ],
            )
            self.assertEqual(
                (tmp / "sampled_fasta/ncbifam/NF000001.faa").read_text(),
                ">bm0000003\nMKVLA\n>bm0000001\nMKV\n>bm0000002\nMKVL\n",
            )


if __name__ == "__main__":
    unittest.main()
