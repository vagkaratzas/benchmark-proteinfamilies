#!/usr/bin/env python3
"""Run PRE on the committed fixtures through the CLI and check that a recorded seed replays it.

Opt in with BENCHMARK_RUN_PIPELINE_TESTS=1; each run takes about half a minute and needs Nextflow
and a container engine (BENCHMARK_TEST_PROFILE, default `singularity`).
"""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
PROFILE = os.environ.get("BENCHMARK_TEST_PROFILE", "singularity")
OUTPUTS = ("combined_decoy.faa", "id_registry.tsv", "universe.sha256")


@unittest.skipUnless(
    os.environ.get("BENCHMARK_RUN_PIPELINE_TESTS") and shutil.which("nextflow"),
    "set BENCHMARK_RUN_PIPELINE_TESTS=1 with nextflow on PATH",
)
class SeedReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._tmp.name)
        cls.runs = 0

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def pre(self, *seed_args):
        """Run PRE; without seed arguments the seed is unset (the test profile would set 1)."""
        SeedReplayTest.runs += 1
        run = self.tmp / f"run{SeedReplayTest.runs}"
        run.mkdir()
        unset = run / "unset_seed.config"
        unset.write_text("params.seed = null\n")
        extra = [] if seed_args else ["-c", str(unset)]
        result = subprocess.run(
            ["nextflow", "run", str(REPO), "-profile", f"test_pre,{PROFILE}"]
            + extra
            + ["--outdir", str(run / "out")]
            + list(seed_args),
            cwd=run,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        universe = {name: (run / "out" / "pre" / name).read_bytes() for name in OUTPUTS}
        # The fixture samples the same families under any seed, so equal outputs alone would not
        # show that a sampling step was given the seed.
        commands = "".join(
            path.read_text() for path in run.glob("work/*/*/.command.sh")
        )
        self.assertEqual(
            re.findall(r"--seed\s+(\S+)", commands),
            [self.header(universe, "seed")] * 3,
        )
        return universe

    def header(self, universe, key):
        match = re.search(
            rf"^# {key}=(\S+)$", universe["id_registry.tsv"].decode(), re.M
        )
        self.assertIsNotNone(match, f"no `# {key}=` line in the registry header")
        return match.group(1)

    def test_drawn_seed_replays_the_universe(self):
        drawn = self.pre()
        seed = self.header(drawn, "seed")
        self.assertTrue(0 <= int(seed) <= 2**31 - 1)
        self.assertEqual(self.pre("--seed", seed), drawn)

    def test_seed_zero_and_seven_repeat_exactly(self):
        for seed in ("0", "7"):
            with self.subTest(seed=seed):
                first = self.pre("--seed", seed)
                self.assertEqual(self.header(first, "seed"), seed)
                self.assertEqual(self.pre("--seed", seed), first)


if __name__ == "__main__":
    unittest.main()
