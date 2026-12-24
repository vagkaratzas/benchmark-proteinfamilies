#!/usr/bin/env python3

import csv
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "assets" / "fixtures"
sys.path.insert(0, str(REPO / "bin"))

from benchmark_ids import load_registry, resolve  # noqa: E402
from post_common import read_sequence_hashes, write_originals  # noqa: E402

COLLISIONS = FIXTURES / "collisions"
# Two layers share one record (A_B/1-8, bm0000001); bm0000002 is panther's, bm0000003 pfam's.
SHARED = {
    "metadata": COLLISIONS / "sampled_metadata.csv",
    "dbs": {"panther": COLLISIONS / "panther_same", "pfam": COLLISIONS / "pfam"},
}
OTHER = {
    "metadata": FIXTURES / "universe" / "sampled_metadata.csv",
    "dbs": {
        "panther": FIXTURES / "db_metadata" / "panther",
        "pfam": FIXTURES / "db_metadata" / "pfam",
    },
}
LEGACY_NOTE = "Legacy id_registry.tsv"


class VerifyUniverseTest(unittest.TestCase):
    def setUp(self):
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        self.tmp = Path(tmpdir.name)

    def run_script(self, script, *args):
        return subprocess.run(
            [sys.executable, str(REPO / "bin" / script), *map(str, args)],
            cwd=tempfile.mkdtemp(dir=self.tmp),
            env={**os.environ, "PYTHONPATH": str(REPO / "bin")},
            text=True,
            capture_output=True,
        )

    def pre(self, metadata, dbs):
        """The real PRE scripts' output for these databases."""
        out = Path(tempfile.mkdtemp(dir=self.tmp))
        files = {
            "registry": out / "id_registry.tsv",
            "universe": out / "combined_decoy.faa",
            "checksum": out / "universe.sha256",
            "metadata": out / "updated_sampled_metadata.csv",
            "sampled_fasta": out / "sampled_fasta",
        }
        for script, args in (
            (
                "prepare_benchmark_fasta.py",
                [
                    *("--metadata_file", metadata),
                    *(x for db, path in dbs.items() for x in ("--db", f"{db}={path}")),
                    *("--output_folder", files["sampled_fasta"]),
                    *("--updated_metadata_file", files["metadata"]),
                    *("--combined_fasta", out / "combined_db.faa"),
                    *("--id_registry", out / "family_registry.tsv"),
                    *("--combined_db_sha256", out / "combined_db.sha256"),
                    *("--seed", "1"),
                ],
            ),
            (
                "combine_decoy_fasta.py",
                [
                    *("--families_fasta", out / "combined_db.faa"),
                    *("--decoys_fasta", FIXTURES / "pre" / "decoys.fasta"),
                    *("--combined_fasta", files["universe"]),
                    *("--id_registry", out / "family_registry.tsv"),
                    *("--output_registry", files["registry"]),
                    *("--universe_sha256", files["checksum"]),
                ],
            ),
        ):
            result = self.run_script(script, *args)
            self.assertEqual(result.returncode, 0, result.stderr)
        return files

    def verify(self, files):
        return self.run_script(
            "verify_universe.py",
            *("--id_registry", files["registry"]),
            *("--pre_universe_fasta", files["universe"]),
            *("--pre_universe_sha256", files["checksum"]),
            *("--metadata", files["metadata"]),
            *("--sampled_fasta_dir", files["sampled_fasta"]),
        )

    def registry_text(self, files, edit):
        path = self.tmp / "edited_registry.tsv"
        path.write_text(edit(files["registry"].read_text()))
        return {**files, "registry": path}

    def legacy(self, files):
        return self.registry_text(
            files,
            lambda text: "".join(
                line for line in text.splitlines(True) if not line.startswith("#")
            ),
        )

    def assert_rejected(self, result, message):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(message, result.stderr)

    def assert_accepted(self, result, stdout=""):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout[: len(stdout) or None], stdout)

    def test_files_of_one_run_are_accepted(self):
        self.assert_accepted(self.verify(self.pre(**SHARED)))

    def test_legacy_registries_pass_with_a_note(self):
        universe = FIXTURES / "universe"
        fixture = {
            "registry": universe / "id_registry.tsv",
            "universe": universe / "combined_decoy.faa",
            "checksum": universe / "universe.sha256",
            "metadata": universe / "sampled_metadata.csv",
            "sampled_fasta": universe / "sampled_fasta",
        }
        self.assert_accepted(self.verify(fixture), LEGACY_NOTE)
        # Opaque-looking ids do not make a version 2 registry.
        self.assert_accepted(self.verify(self.legacy(self.pre(**SHARED))), LEGACY_NOTE)

    def test_version_2_header_rules(self):
        files = self.pre(**SHARED)
        cases = {
            "no digest": (
                lambda text: text.replace("# references_sha256", "# other"),
                "must carry '# references_sha256='",
            ),
            "empty digest": (
                lambda text: "".join(
                    "# references_sha256=\n" if "references_sha256" in line else line
                    for line in text.splitlines(True)
                ),
                "must carry '# references_sha256='",
            ),
            "unknown version": (
                lambda text: text.replace("registry_version=2", "registry_version=3"),
                "Unknown registry_version",
            ),
        }
        for label, (edit, message) in cases.items():
            with self.subTest(label):
                self.assert_rejected(
                    self.verify(self.registry_text(files, edit)), message
                )

    def test_version_2_with_a_source_id_is_rejected(self):
        universe = FIXTURES / "universe"
        registry = self.tmp / "marked.tsv"
        registry.write_text(
            "# registry_version=2\n# references_sha256=x\n"
            + (universe / "id_registry.tsv").read_text()
        )
        result = self.verify(
            {
                "registry": registry,
                "universe": universe / "combined_decoy.faa",
                "checksum": universe / "universe.sha256",
                "metadata": universe / "sampled_metadata.csv",
                "sampled_fasta": universe / "sampled_fasta",
            }
        )
        self.assert_rejected(result, "must hold only opaque ids")

    def test_files_of_two_runs_are_rejected(self):
        files, other = self.pre(**SHARED), self.pre(**OTHER)
        does_not_describe = "does not describe the universe FASTA"
        not_those = "are not those of this registry"
        cases = {
            "registry": (["registry"], does_not_describe),
            "registry and its references": (
                ["registry", "metadata", "sampled_fasta"],
                does_not_describe,
            ),
            "references": (["metadata", "sampled_fasta"], not_those),
            "metadata": (["metadata"], not_those),
            "sampled FASTAs": (["sampled_fasta"], not_those),
            "checksum": (["checksum"], "Universe checksum mismatch"),
        }
        for label, (swapped, message) in cases.items():
            with self.subTest(label):
                mixed = {**files, **{key: other[key] for key in swapped}}
                self.assert_rejected(self.verify(mixed), message)
        # A legacy registry is held to the universe FASTA too.
        mixed = {**files, "registry": self.legacy(other)["registry"]}
        self.assert_rejected(self.verify(mixed), does_not_describe)

    def test_registry_row_without_a_universe_record_is_rejected(self):
        files = self.pre(**SHARED)
        row = "bm0000009\tx\tx\tdecoy\t-\t-\t-\t4\tabc\n"
        result = self.verify(self.registry_text(files, lambda text: text + row))
        self.assert_rejected(result, "1 ids are missing from one of them")

    def prepare(self, files, msa, input_fasta):
        run = Path(tempfile.mkdtemp(dir=self.tmp))
        (run / "msas").mkdir()
        (run / "msas" / "family_1.faa").write_text(msa)
        (run / "input.fasta").write_text(input_fasta)
        return self.run_script(
            "prepare_run.py",
            *("--msas", run / "msas"),
            *("--output_dir", "flat"),
            *("--input_fasta", run / "input.fasta"),
            *("--original_base_dir", files["sampled_fasta"]),
            *("--metadata", files["metadata"]),
            *("--id_registry", files["registry"]),
            *("--pre_universe_fasta", files["universe"]),
            *("--pre_universe_sha256", files["checksum"]),
        )

    def test_input_fasta_of_this_universe_is_accepted(self):
        files = self.pre(**SHARED)
        universe = files["universe"].read_text()
        msa = ">bm0000001/2-5\nKV-L\n"
        cases = {
            "the whole universe": universe,
            "a subset": ">bm0000001 a description\nMKVLAAG\n",
            "gaps and lower case": ">bm0000001\nMKV-l.aaG\n",
        }
        for label, input_fasta in cases.items():
            with self.subTest(label):
                self.assert_accepted(self.prepare(files, msa, input_fasta))

    def test_bad_input_fasta_is_rejected(self):
        files, other = self.pre(**SHARED), self.pre(**OTHER)
        good = ">bm0000001\nMKVLAAG\n"
        msa = ">bm0000001\nMKVLAAG\n"
        cases = {
            "another universe": (msa, other["universe"].read_text(), "input_fasta: "),
            "another universe's bm0000001": (
                msa,
                ">bm0000001\nAAAA\n",
                "1 sequences differ from the universe's: bm0000001",
            ),
            "empty": (msa, "", "input_fasta holds no sequences"),
            "repeated id": (msa, good + good, "Repeated id"),
            "unknown id": (
                msa,
                good + ">nope\nMKVLAAG\n",
                "1 ids are not in the universe: nope",
            ),
            "rewritten id": (
                msa,
                good + ">bm0000002_1_7\nRRRSSTT\n",
                "not in the universe: bm0000002_1_7",
            ),
            "MSA member not consumed": (
                msa + ">bm0000002/1-3\nRRR\n",
                good,
                "1 MSA members are not in input_fasta: bm0000002",
            ),
        }
        for label, (msas, input_fasta, message) in cases.items():
            with self.subTest(label):
                self.assert_rejected(self.prepare(files, msas, input_fasta), message)

    def coverage(self, files, input_ids=None):
        originals = self.tmp / "originals.tsv"
        write_originals(
            originals,
            files["sampled_fasta"],
            files["metadata"],
            load_registry(files["registry"], files["universe"]),
            input_ids,
        )
        counts = self.tmp / "counts.tsv"
        counts.write_text("universe_id\tcount\nbm0000002\t1\n")
        output = self.tmp / "coverage.tsv"
        result = self.run_script(
            "calculate_db_sequence_coverage.py",
            *("--original_counts", counts),
            *("--originals", originals),
            *("--pre_universe_fasta", files["universe"]),
            *("--pre_universe_sha256", files["checksum"]),
            *("--output", output),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        with output.open() as handle:
            return {
                row["db"]: (row["matched"], row["total"], row["input_loss"])
                for row in csv.DictReader(handle, delimiter="\t")
            }

    def test_input_loss_counts_a_shared_id_in_both_layers(self):
        files = self.pre(**SHARED)
        self.assertEqual(
            self.coverage(files, {"bm0000002"}),
            {"panther": ("1", "2", "1"), "pfam": ("0", "2", "2")},
        )
        self.assertEqual(
            self.coverage(files, set(read_sequence_hashes(files["universe"]))),
            {"panther": ("1", "2", "0"), "pfam": ("0", "2", "0")},
        )
        # Unknown is not zero.
        self.assertEqual(
            self.coverage(files),
            {"panther": ("1", "2", ""), "pfam": ("0", "2", "")},
        )

    def test_accession_equal_to_another_rows_opaque_id(self):
        db = self.tmp / "pfam"
        db.mkdir()
        (db / "PF00001.sto").write_text(
            "# STOCKHOLM 1.0\naaa/1-7 MKVLAAG\nbm0000001/1-7 RRRSSTT\n//\n"
        )
        metadata = self.tmp / "one_family.csv"
        metadata.write_text("interpro_id,db,dbkey\nIPR000001,pfam,PF00001\n")
        files = self.pre(metadata, {"pfam": db})
        registry = load_registry(files["registry"])
        self.assertEqual(registry.rows["bm0000002"]["parent_id"], "bm0000001")

        for raw_id in (
            "bm0000001",
            "bm0000001/1-7",
            "bm0000001_1_7",
            "bm0000001_1_7/2-3",
        ):
            with self.subTest(raw_id):
                self.assertEqual(resolve(raw_id, registry).universe_id, "bm0000001")
        self.assertEqual(resolve("aaa", registry).status, "unmapped")

        legacy = load_registry(self.legacy(files)["registry"])
        self.assertEqual(resolve("bm0000001", legacy).status, "ambiguous")
        self.assertEqual(resolve("aaa", legacy).universe_id, "bm0000001")


if __name__ == "__main__":
    unittest.main()
