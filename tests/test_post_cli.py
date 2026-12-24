#!/usr/bin/env python3
"""Run POST through the CLI: options that arrive as strings, and checks that `-resume` must not skip.

Opt in with BENCHMARK_RUN_PIPELINE_TESTS=1, as tests/test_seed_replay.py.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
PROFILE = os.environ.get("BENCHMARK_TEST_PROFILE", "singularity")


@unittest.skipUnless(
    os.environ.get("BENCHMARK_RUN_PIPELINE_TESTS") and shutil.which("nextflow"),
    "set BENCHMARK_RUN_PIPELINE_TESTS=1 with nextflow on PATH",
)
class PostCliTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name)
        self.pre = self.run_dir / "pre"
        shutil.copytree(REPO / "assets/fixtures/expected/pre_universe", self.pre)
        self.msa = self.run_dir / "msas" / "family_1.faa"
        self.msa.parent.mkdir()
        self.msa.write_text(">bm0000001/1-3\nAAA\n")
        (self.run_dir / "sheet.csv").write_text(
            f"sample,tool,msa_dir,clustering_tsv\nrun,v3,{self.msa.parent},\n"
        )

    def post(self, *extra):
        result = subprocess.run(
            ["nextflow", "run", str(REPO), "-profile", f"test,{PROFILE}"]
            + ["--outdir", "out", "--post_samplesheet", "sheet.csv"]
            + ["--pre_id_registry", str(self.pre / "id_registry.tsv")]
            + ["--pre_universe_fasta", str(self.pre / "combined_decoy.faa")]
            + ["--pre_universe_sha256", str(self.pre / "universe.sha256")]
            + [
                "--pre_sampled_metadata",
                str(self.pre / "updated_sampled_metadata.csv"),
            ]
            + ["--pre_sampled_fasta_dir", str(self.pre / "sampled_fasta")]
            + ["--skip_multiqc", "true", *extra],
            cwd=self.run_dir,
            capture_output=True,
            text=True,
        )
        return result.returncode, result.stdout + result.stderr

    def test_a_pre_file_that_changes_during_the_run_fails_it(self):
        metadata = self.pre / "updated_sampled_metadata.csv"
        config = self.run_dir / "touch.config"
        config.write_text(
            f"process {{ withName: 'SCORE_RUN' {{ beforeScript = 'touch {metadata}' }} }}\n"
        )
        code, output = self.post("-c", str(config))
        self.assertNotEqual(code, 0, output)
        self.assertIn("The PRE files changed while POST was reading them", output)

    def test_a_pre_path_that_the_shell_would_expand_fails(self):
        self.pre = self.pre.rename(self.run_dir / "pre[1]")
        code, output = self.post()
        self.assertNotEqual(code, 0, output)
        self.assertIn("The full path of a PRE file must not contain", output)

    def test_min_universe_coverage_is_accepted_and_applied(self):
        code, output = self.post("--min_universe_coverage", "0.9")
        self.assertNotEqual(code, 0, output)
        self.assertIn("universe_coverage 0.250000 is below", output)
        self.assertFalse((self.run_dir / "out" / "post").exists())

    def test_unchanged_inputs_keep_the_scoring_cache(self):
        self.assertEqual(self.post()[0], 0)
        code, output = self.post("-resume")
        self.assertEqual(code, 0, output)
        log = (self.run_dir / ".nextflow.log").read_text().splitlines()
        submitted = [line for line in log if "Submitted process" in line]
        self.assertEqual(len(submitted), 1, submitted)
        self.assertIn("VERIFY_UNIVERSE", submitted[0])

    def test_msa_edited_in_place_is_checked_again(self):
        self.assertEqual(self.post()[0], 0)
        self.msa.write_text(">nope\nAAA\n")
        code, output = self.post("-resume")
        self.assertNotEqual(code, 0, output)
        self.assertIn("unmapped_fraction 1.000000 exceeds", output)

    def test_reference_edited_in_place_is_checked_again(self):
        self.assertEqual(self.post()[0], 0)
        (self.pre / "sampled_fasta/hamap/MF_00001.faa").write_text(">bm0000001\nCCCC\n")
        code, output = self.post("-resume")
        self.assertNotEqual(code, 0, output)
        self.assertIn("are not those of this registry", output)


if __name__ == "__main__":
    unittest.main()
