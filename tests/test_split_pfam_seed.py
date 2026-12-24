#!/usr/bin/env python3

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))

import split_pfam_seed  # noqa: E402


def entry(accession, sequences):
    rows = "".join(f"seq{n} AAAA\n" for n in range(sequences))
    return f"# STOCKHOLM 1.0\n#=GF AC   {accession}\n{rows}//\n"


class SplitPfamSeedTest(unittest.TestCase):
    def split(self, *entries):
        with tempfile.TemporaryDirectory() as tmpdir:
            seed = Path(tmpdir) / "Pfam-A.seed"
            seed.write_text("".join(entries))
            split_pfam_seed.split_seed(seed, Path(tmpdir) / "pfam")
            return sorted(path.name for path in (Path(tmpdir) / "pfam").iterdir())

    def test_one_file_per_family(self):
        names = self.split(entry("PF00001.1", 2), entry("PF00002", 2))
        self.assertEqual(names, ["PF00001.sto", "PF00002.sto"])

    def test_entries_cut_by_a_read_are_written_whole(self):
        entries = [entry("PF00001.1", 2), entry("PF00002.1", 3)]
        with tempfile.TemporaryDirectory() as tmpdir:
            seed = Path(tmpdir) / "Pfam-A.seed"
            seed.write_text("".join(entries))
            for size in range(1, 9):
                with mock.patch.object(split_pfam_seed, "CHUNK_BYTES", size):
                    split_pfam_seed.split_seed(seed, Path(tmpdir) / "pfam")
                files = sorted((Path(tmpdir) / "pfam").iterdir())
                self.assertEqual([path.read_text() for path in files], entries)

    def test_two_versions_of_one_family_fail_naming_both(self):
        # The second holds one record: it would have replaced the first and its count.
        with self.assertRaisesRegex(ValueError, r"PF00001\.1 and PF00001\.2"):
            self.split(entry("PF00001.1", 3), entry("PF00001.2", 1))

    def test_two_accessions_in_one_entry_fail(self):
        with self.assertRaisesRegex(ValueError, "INVALID and PF00001"):
            self.split(entry("INVALID\n#=GF AC   PF00001.1", 2))

    def test_an_accession_line_without_exactly_one_accession_fails(self):
        for accession in ("PF00001.1 PF00002.1", ""):
            with self.subTest(accession):
                with self.assertRaisesRegex(ValueError, "Not a Pfam accession"):
                    self.split(entry(accession, 2))
        with self.assertRaisesRegex(ValueError, "two accessions"):
            self.split(entry("\n#=GF AC   PF00001.1", 2))

    def test_an_accession_that_is_a_path_fails(self):
        with tempfile.TemporaryDirectory() as outside:
            with self.assertRaisesRegex(ValueError, "Not a Pfam accession"):
                self.split(entry("PF00001.1", 2), entry(f"{outside}/evil", 2))
            self.assertEqual(list(Path(outside).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
