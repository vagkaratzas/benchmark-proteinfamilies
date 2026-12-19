#!/usr/bin/env python3

import io
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "assets" / "fixtures" / "universe"
SEQUENCE = b">1814953751\nMAAA\n"


def entry(name, kind=tarfile.REGTYPE, linkname=""):
    member = tarfile.TarInfo(name)
    member.type = kind
    member.linkname = linkname
    return member


class PrepareRunTest(unittest.TestCase):
    def setUp(self):
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        self.tmp = Path(tmpdir.name)
        self.registry = FIXTURE / "id_registry.tsv"
        self.universe = FIXTURE / "combined_decoy.faa"
        self.checksum = FIXTURE / "universe.sha256"

    def run_script(self, script, *args):
        cwd = Path(tempfile.mkdtemp(dir=self.tmp))
        result = subprocess.run(
            [
                sys.executable,
                str(REPO / "bin" / script),
                *("--id_registry", str(self.registry)),
                *("--pre_universe_fasta", str(self.universe)),
                *("--pre_universe_sha256", str(self.checksum)),
                *map(str, args),
            ],
            cwd=cwd,
            env={**os.environ, "PYTHONPATH": str(REPO / "bin")},
            text=True,
            capture_output=True,
        )
        return result, cwd

    def prepare(self, msas, *args):
        result, cwd = self.run_script(
            "prepare_run.py", "--msas", msas, "--output_dir", "msas", *args
        )
        return result, cwd / "msas"

    def score(self, msas, *args):
        return self.run_script(
            "calculate_jaccard_similarity.py",
            *("--use_case_dir", msas),
            *("--original_base_dir", FIXTURE / "sampled_fasta"),
            *("--metadata", FIXTURE / "sampled_metadata.csv"),
            *("--output_file", "jaccard.csv"),
            *args,
        )[0]

    def archive(self, *members):
        path = self.tmp / "msas.tar.gz"
        with tarfile.open(path, "w:gz") as tar:
            for member in members:
                member.size = len(SEQUENCE) if member.isreg() else 0
                tar.addfile(member, io.BytesIO(SEQUENCE))
        return path

    def directory(self, **files):
        path = Path(tempfile.mkdtemp(dir=self.tmp))
        for name, text in files.items():
            (path / name.replace("__", ".")).write_text(text)
        return path

    def assert_rejected(self, result, message):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(message, result.stderr)

    def test_accepted_layouts_give_the_same_flat_folder(self):
        layouts = {
            "flat": [entry("a.aln"), entry("b.aln")],
            "wrapped": [
                entry("run", tarfile.DIRTYPE),
                entry("run/a.aln"),
                entry("run/b.aln"),
            ],
            "wrapped, no directory entry": [entry("run/a.aln"), entry("run/b.aln")],
            "tar of .": [
                entry(".", tarfile.DIRTYPE),
                entry("./a.aln"),
                entry("./b.aln"),
            ],
        }
        for label, members in layouts.items():
            with self.subTest(label):
                result, msas = self.prepare(self.archive(*members))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    {path.name: path.read_bytes() for path in msas.iterdir()},
                    {"a.aln": SEQUENCE, "b.aln": SEQUENCE},
                )

    def test_bad_archive_members_are_rejected(self):
        good = entry("a.aln")
        cases = {
            "symlink": [good, entry("b.aln", tarfile.SYMTYPE, "a.aln")],
            "hard link": [good, entry("b.aln", tarfile.LNKTYPE, "a.aln")],
            "fifo": [good, entry("b.aln", tarfile.FIFOTYPE)],
            "device": [good, entry("b.aln", tarfile.CHRTYPE)],
            "parent path": [good, entry("../b.aln")],
            "parent path inside": [entry("run/../b.aln")],
            "parent directory entry": [entry("..", tarfile.DIRTYPE), good],
            "absolute path": [good, entry("/b.aln")],
            "nested file": [entry("run/a.aln"), entry("run/deep/b.aln")],
            "nested directory": [
                entry("run/a.aln"),
                entry("run/deep", tarfile.DIRTYPE),
            ],
            "top level and directory": [good, entry("run/b.aln")],
            "two top directories": [entry("run/a.aln"), entry("other/b.aln")],
            "same name twice": [good, entry("a.aln")],
        }
        for label, members in cases.items():
            with self.subTest(label):
                result, msas = self.prepare(self.archive(*members))
                self.assert_rejected(result, "Archive ")
                self.assertEqual(list(msas.iterdir()), [])

    def test_two_files_of_one_family_are_rejected(self):
        record = SEQUENCE.decode()
        sources = {
            "directory": self.directory(family_1__faa=record, family_1__sto=record),
            "archive": self.archive(entry("family_1.faa"), entry("family_1.sto")),
        }
        for label, msas in sources.items():
            with self.subTest(label):
                result, _msas = self.prepare(msas)
                self.assert_rejected(
                    result, "'family_1.faa' and 'family_1.sto' both name family"
                )

    def test_no_records_is_rejected(self):
        record = SEQUENCE.decode()
        nested = self.directory()
        (nested / "deep").mkdir()
        (nested / "deep" / "a.aln").write_text(record)
        cases = {
            "empty file": self.directory(a__aln=""),
            "unknown extension": self.directory(a__txt=record),
            "files one level down": nested,
        }
        for label, msas in cases.items():
            with self.subTest(label):
                self.assert_rejected(self.prepare(msas)[0], "No MSA records")

    def test_a_record_without_a_sequence_is_rejected(self):
        msas = self.directory(a__faa=SEQUENCE.decode() + ">1814953751/2-3\n")
        self.assert_rejected(
            self.prepare(msas)[0], "a.faa: 1 records without a sequence: 1814953751/2-3"
        )

    def test_plain_fas_is_scored_and_other_files_are_named(self):
        record = SEQUENCE.decode()
        sources = {
            "directory": self.directory(a__faa=record, b__fas=record, c__txt=record),
            "archive": self.archive(entry("a.faa"), entry("b.fas"), entry("c.txt")),
        }
        for label, msas in sources.items():
            with self.subTest(label):
                result, flat = self.prepare(msas)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue((flat / "b.fas").exists())
                self.assertIn("1 entries of msa_dir are not scored", result.stderr)
                self.assertIn(": c.txt", result.stderr)

    def assert_same_gate(self, msas, args, message=None):
        prepared, _msas = self.prepare(msas, *args)
        scored = self.score(msas, *args)
        self.assertEqual(prepared.returncode, scored.returncode, prepared.stderr)
        self.assertEqual(prepared.stderr, scored.stderr)
        if message is None:
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
        else:
            self.assert_rejected(prepared, message)

    def test_gates_match_scoring_on_a_stockholm_alignment(self):
        stockholm = self.directory(
            a__aln="# STOCKHOLM 1.0\n1814953751/1-4 MAaA.A\nnope/1-4 MAA-A.\n//\n"
        )
        self.assert_same_gate(
            stockholm,
            ["--max_unmapped_fraction", "0.4"],
            "unmapped_fraction 0.500000 exceeds",
        )
        self.assert_same_gate(stockholm, ["--max_unmapped_fraction", "0.5"])

    def test_gates_match_scoring_on_a_fragment_resolved_by_substring(self):
        # X_1_2 is a registry id and also "X, residues 1 to 2": only the sequence tells.
        fragment = self.directory(a__faa=">X_1_2\nGG\n")
        self.assert_same_gate(fragment, ["--max_ambiguous_fraction", "0"])
        both = self.directory(a__faa=">X_1_2\nM\n")
        self.assert_same_gate(
            both, ["--max_ambiguous_fraction", "0"], "ambiguous_fraction 1.000000"
        )

    def test_another_universe_is_rejected(self):
        self.universe = self.tmp / "other.faa"
        self.universe.write_text(">other\nMAAA\n")
        result, _msas = self.prepare(FIXTURE / "tool_clean")
        self.assert_rejected(result, "Universe checksum mismatch")


if __name__ == "__main__":
    unittest.main()
