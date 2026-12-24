#!/usr/bin/env python3

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "bin"))

import prepare_benchmark_fasta  # noqa: E402

FIXTURES = REPO / "assets" / "fixtures"


def make_references(root: Path):
    (root / "sampled_fasta" / "pfam").mkdir(parents=True)
    (root / "updated_sampled_metadata.csv").write_text("interpro_id,db\nIPR1,PFAM\n")
    (root / "sampled_fasta" / "pfam" / "PF1.faa").write_text(">bm0000001\nAAAA\n")
    return root / "updated_sampled_metadata.csv", root / "sampled_fasta"


class ReferencesDigestTest(unittest.TestCase):
    def digest(self, root: Path):
        return prepare_benchmark_fasta.references_digest(
            root / "updated_sampled_metadata.csv", root / "sampled_fasta"
        )

    def test_digest_ignores_where_the_files_sit(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            a, b = Path(tmpdir) / "a", Path(tmpdir) / "elsewhere" / "b"
            make_references(a)
            shutil.copytree(a, b)
            self.assertEqual(self.digest(a), self.digest(b))

    def test_digest_changes_with_any_reference_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            metadata, fasta_dir = make_references(root)
            base = self.digest(root)

            metadata.write_text("interpro_id,db\nIPR2,PFAM\n")
            self.assertNotEqual(base, self.digest(root))
            metadata.write_text("interpro_id,db\nIPR1,PFAM\n")
            self.assertEqual(base, self.digest(root))

            (fasta_dir / "pfam" / "PF1.faa").write_text(">bm0000001\nAAAT\n")
            self.assertNotEqual(base, self.digest(root))
            (fasta_dir / "pfam" / "PF1.faa").write_text(">bm0000001\nAAAA\n")

            (fasta_dir / "pfam" / "PF2.faa").write_text(">bm0000002\nCCCC\n")
            self.assertNotEqual(base, self.digest(root))

    def test_registry_header_records_seed_and_digest(self):
        for seed in ("7", "0"):
            with self.subTest(seed=seed), tempfile.TemporaryDirectory() as tmpdir:
                out = Path(tmpdir)
                args = [
                    sys.executable,
                    str(REPO / "bin" / "prepare_benchmark_fasta.py"),
                    "--metadata_file",
                    str(FIXTURES / "universe" / "sampled_metadata.csv"),
                    "--output_folder",
                    str(out / "sampled_fasta"),
                    "--updated_metadata_file",
                    str(out / "updated_sampled_metadata.csv"),
                    "--combined_fasta",
                    str(out / "combined_db.faa"),
                    "--id_registry",
                    str(out / "id_registry.tsv"),
                    "--combined_db_sha256",
                    str(out / "combined_db.sha256"),
                    "--log_file",
                    str(out / "log.txt"),
                    "--seed",
                    seed,
                ]
                for db in ("hamap", "ncbifam", "panther", "pfam"):
                    args += ["--db", f"{db}={FIXTURES / 'db_metadata' / db}"]
                result = subprocess.run(args, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)

                header = [
                    line
                    for line in (out / "id_registry.tsv").read_text().splitlines()
                    if line.startswith("#")
                ]
                self.assertEqual(
                    header,
                    [
                        "# registry_version=2",
                        f"# seed={seed}",
                        f"# references_sha256={self.digest(out)}",
                    ],
                )


if __name__ == "__main__":
    unittest.main()
