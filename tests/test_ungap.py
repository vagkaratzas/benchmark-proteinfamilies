#!/usr/bin/env python3

import sys
import unittest
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))

import benchmark_ids
import combine_decoy_fasta
import prepare_benchmark_fasta


class UngapTest(unittest.TestCase):
    def test_insert_residues_are_kept_in_upper_case(self):
        # The scripts run alone in their containers, so each has its own copy of the rule.
        for module in (benchmark_ids, combine_decoy_fasta, prepare_benchmark_fasta):
            with self.subTest(module=module.__name__):
                self.assertEqual(module.ungap("AC-d.eF"), "ACDEF")
                self.assertEqual(module.sha1_of("AC-d.eF"), module.sha1_of("ACDEF"))


if __name__ == "__main__":
    unittest.main()
