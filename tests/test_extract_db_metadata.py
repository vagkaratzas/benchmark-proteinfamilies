#!/usr/bin/env python3

import csv
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from Bio import AlignIO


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

    def test_stockholm_records_are_counted_as_extraction_reads_them(self):
        count = load("extract_db_metadata").count_sequences
        head, end = "# STOCKHOLM 1.0\n#=GS a/1-3 AC P1.1\n", "//\n"
        files = {
            "blocks": (head + "a/1-3 MK.\nb/1-3 MKV\n\na/1-3 AA\nb/1-3 A-\n" + end, 2),
            "no end line": (head + "a/1-3 MKV\n", 1),
            "windows": ((head + "a/1-3 MKV\nb MKA\n" + end).replace("\n", "\r\n"), 2),
            "repeated name": (head + "a/1-3 MKV\na/1-3 MKV\nb/1-3 MKV\n" + end, None),
            "different lengths": (head + "a/1-3 MKV\nb/1-3 MK\n" + end, None),
            "no sequence": (head + "a/1-3\n" + end, None),
            "empty": (head + end, None),
            "two alignments": (head + "a MKV\n" + end + head + "b MKV\n" + end, None),
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "PF00001.sto"
            for name, (text, expected) in files.items():
                with self.subTest(name):
                    path.write_bytes(text.encode())
                    if expected is None:
                        with self.assertRaises(ValueError):
                            count(path)
                        with self.assertRaises(ValueError):
                            AlignIO.read(path, "stockholm")
                    else:
                        self.assertEqual(count(path), expected)
                        self.assertEqual(len(AlignIO.read(path, "stockholm")), expected)

    def test_the_count_is_the_number_of_sequences_that_extraction_keeps(self):
        files = {
            "fasta": ">a\nMK-V\n>b\nmk.\nv\n>c\nMKA\n",
            "stockholm": "# STOCKHOLM 1.0\na MK-V\nb mk.v\nc MKA-\n//\n",
        }
        count = load("extract_db_metadata").count_sequences
        extract = load("prepare_benchmark_fasta").convert_family
        with tempfile.TemporaryDirectory() as tmpdir:
            for fmt, text in files.items():
                with self.subTest(fmt):
                    path = Path(tmpdir) / fmt
                    path.write_text(text)
                    self.assertEqual(count(path), 2)
                    self.assertEqual(len(extract(path, fmt, {})), 2)

    def test_a_file_that_cannot_be_read_stops_the_run(self):
        module = load("extract_db_metadata")
        with tempfile.TemporaryDirectory() as tmpdir:
            (Path(tmpdir) / "PF00001.sto").write_text("# STOCKHOLM 1.0\na MKV\n//\n")
            with mock.patch.object(module, "count_sequences", side_effect=OSError):
                with self.assertRaises(OSError):
                    module.write_metadata(tmpdir, Path(tmpdir) / "out.tsv", "pfam")


if __name__ == "__main__":
    unittest.main()
