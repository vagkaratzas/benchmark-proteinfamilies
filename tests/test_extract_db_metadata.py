#!/usr/bin/env python3

import csv
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "assets" / "fixtures" / "db_metadata"
EXPECTED = REPO / "assets" / "fixtures" / "expected"
SCRIPT = REPO / "bin" / "extract_db_metadata.py"


def load(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "bin" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ExtractDbMetadataTest(unittest.TestCase):
    def test_new_extractor_matches_old_per_database_outputs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            for db_type in ("hamap", "ncbifam", "panther", "pfam"):
                observed = tmp / f"{db_type}_metadata.tsv"
                result = subprocess.run(
                    [
                        sys.executable,
                        str(SCRIPT),
                        "--db_type",
                        db_type,
                        str(FIXTURE / db_type),
                        str(observed),
                    ],
                    cwd=REPO,
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                self.assertEqual(
                    observed.read_bytes(),
                    (EXPECTED / f"{db_type}_metadata.tsv").read_bytes(),
                )

    def test_ncbifam_nf_seed_id_drops_version_suffix(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            observed = Path(tmpdir) / "ncbifam_metadata.tsv"
            subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--db_type",
                    "ncbifam",
                    str(FIXTURE / "ncbifam"),
                    str(observed),
                ],
                check=True,
                cwd=REPO,
            )
            with observed.open(newline="") as handle:
                rows = {
                    row["id"]: row for row in csv.DictReader(handle, delimiter="\t")
                }
            self.assertIn("NF000001", rows)
            self.assertNotIn("NF000001.1", rows)

    def test_extraction_uses_the_counting_filename_rule(self):
        counting = load("extract_db_metadata").DB_RULES
        extraction = load("prepare_benchmark_fasta").DB_RULES
        self.assertEqual(set(counting), set(extraction))
        names = ["MF_00001.msa", "NF000001.1.SEED", "TIGR00001.SEED", "PTHR00001.fasta"]
        names += ["PTHR00001.SF1.fasta", "PF00001.sto", "PF00001.1.sto"]
        for db, (extension, id_from_name) in extraction.items():
            self.assertEqual(extension, counting[db]["extension"])
            for name in names:
                self.assertEqual(id_from_name(name), counting[db]["id_from_name"](name))

    def test_a_directory_named_like_an_alignment_is_not_a_family_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            seed = Path(tmpdir) / "NF000001.1.SEED"
            seed.write_text(">a\nMKVLAAG\n")
            (Path(tmpdir) / "NF000001.2.SEED").mkdir()
            expected = {"NF000001": seed}
            counting = load("extract_db_metadata").family_files(tmpdir, "ncbifam")
            extraction = load("prepare_benchmark_fasta").family_files(
                Path(tmpdir), "ncbifam"
            )
            self.assertEqual(counting, expected)
            self.assertEqual(extraction, expected)


if __name__ == "__main__":
    unittest.main()
