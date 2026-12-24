#!/usr/bin/env python3

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]


def run_command(args):
    result = subprocess.run(args, cwd=REPO, text=True, capture_output=True)
    if result.returncode != 0:
        raise AssertionError(result.stderr + result.stdout)


class DeterminismTest(unittest.TestCase):
    def write_interpro_pool(self, tmp):
        tmp.mkdir(parents=True, exist_ok=True)
        metadata = tmp / "interpro.tsv"
        tree = tmp / "tree.txt"
        rows = ["interpro_id\tdb\tdbkey\tprotein_count"]
        tree_rows = []
        for idx in range(5000):
            ipr = f"IPR{idx:06d}"
            rows.append(f"{ipr}\tPFAM\tPF{idx:05d}\t10")
            tree_rows.append(f"{ipr}::Family {idx}")
        metadata.write_text("\n".join(rows) + "\n")
        tree.write_text("\n".join(tree_rows) + "\n")
        return metadata, tree

    def sample_interpro(self, tmp, seed=None):
        output = tmp / f"sampled_{seed if seed is not None else 'none'}.csv"
        logfile = tmp / f"sampled_{seed if seed is not None else 'none'}.log"
        metadata, tree = self.write_interpro_pool(tmp)
        args = [
            sys.executable,
            str(REPO / "bin" / "sample_interpro.py"),
            "--interpro_file",
            str(metadata),
            "--tree_file",
            str(tree),
            "--min_membership",
            "1",
            "--num_per_db",
            "20",
            "--logfile",
            str(logfile),
            "--output",
            str(output),
        ]
        if seed is not None:
            args.extend(["--seed", str(seed)])
        run_command(args)
        return output.read_bytes()

    def test_no_entry_is_picked_twice(self):
        # Entries outside the InterPro tree, half of them in two databases.
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            rows = ["interpro_id\tdb\tdbkey\tprotein_count"]
            for idx in range(60):
                rows.append(f"IPR{idx:06d}\tPFAM\tPF{idx:05d}\t10")
                if idx % 2:
                    rows.append(f"IPR{idx:06d}\tPANTHER\tPTHR{idx:05d}\t10")
            (tmp / "interpro.tsv").write_text("\n".join(rows) + "\n")
            (tmp / "tree.txt").write_text("IPR999999::Unrelated\n")
            run_command(
                [
                    sys.executable,
                    str(REPO / "bin" / "sample_interpro.py"),
                    *("--interpro_file", str(tmp / "interpro.tsv")),
                    *("--tree_file", str(tmp / "tree.txt")),
                    *("--min_membership", "1", "--num_per_db", "15", "--seed", "1"),
                    *("--logfile", str(tmp / "log"), "--output", str(tmp / "out.csv")),
                ]
            )
            picked = [
                line.split(",")[0]
                for line in (tmp / "out.csv").read_text().splitlines()[1:]
            ]
            self.assertEqual(len(picked), 30)
            self.assertEqual(len(set(picked)), 30)

    def draw_decoy_pool(self, tmp, seed=None):
        tmp.mkdir(parents=True, exist_ok=True)
        (tmp / "swissprot.fasta").write_text(
            "".join(f">sp_{idx:05d}\nMG{idx:05d}\n" for idx in range(5000))
        )
        (tmp / "families.faa").write_text(">bm0000001\nMAAA\n")
        args = [sys.executable, str(REPO / "bin" / "sample_decoy_pool.py")]
        args += ["--fasta_file", str(tmp / "swissprot.fasta")]
        args += ["--families_fasta", str(tmp / "families.faa"), "--pool_size", "200"]
        args += [
            "--output_pool",
            str(tmp / "pool"),
            "--output_search_db",
            str(tmp / "db"),
        ]
        if seed is not None:
            args.extend(["--seed", str(seed)])
        run_command(args)
        return (tmp / "pool").read_bytes()

    def test_sample_interpro_seed_produces_byte_identical_metadata(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            self.assertEqual(
                self.sample_interpro(tmp / "seeded_a", seed=123),
                self.sample_interpro(tmp / "seeded_b", seed=123),
            )

    def test_sample_interpro_seeded_picks_are_independent(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            metadata, tree = self.write_interpro_pool(tmp)
            # Two databases of one size, and no entry in the tree, as most InterPro entries are.
            rows = metadata.read_text().splitlines()
            rows += [row.replace("\tPFAM\tPF", "\tPANTHER\tPTHR") for row in rows[1:]]
            metadata.write_text("\n".join(rows) + "\n")
            tree.write_text("IPR999999::Other\n")
            output = tmp / "sampled.csv"
            run_command(
                [sys.executable, str(REPO / "bin" / "sample_interpro.py")]
                + ["--interpro_file", str(metadata), "--tree_file", str(tree)]
                + ["--min_membership", "1", "--num_per_db", "20", "--seed", "123"]
                + ["--logfile", str(tmp / "log"), "--output", str(output)]
            )
            picks = {"PFAM": [], "PANTHER": []}
            for row in output.read_text().splitlines()[1:]:
                ipr, db = row.split(",")[:2]
                picks[db].append(ipr)
            self.assertEqual(len(set(picks["PFAM"])), 20)
            self.assertNotEqual(picks["PFAM"], picks["PANTHER"])

    def test_sample_interpro_unseeded_runs_differ(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            # The pool is large enough that two independent 20-family samples colliding
            # exactly would be vanishingly unlikely; a collision would indicate the
            # unseeded path is effectively deterministic in practice.
            self.assertNotEqual(
                self.sample_interpro(tmp / "unseeded_a"),
                self.sample_interpro(tmp / "unseeded_b"),
            )

    def test_sample_decoy_pool_seed_produces_byte_identical_fasta(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            self.assertEqual(
                self.draw_decoy_pool(tmp / "seeded_a", seed=123),
                self.draw_decoy_pool(tmp / "seeded_b", seed=123),
            )

    def test_sample_decoy_pool_unseeded_runs_differ(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            # Exact equality would require the same ordered 200-record draw from 5000
            # candidates, so this asserts that the seed changes observable behavior.
            self.assertNotEqual(
                self.draw_decoy_pool(tmp / "unseeded_a"),
                self.draw_decoy_pool(tmp / "unseeded_b"),
            )


if __name__ == "__main__":
    unittest.main()
