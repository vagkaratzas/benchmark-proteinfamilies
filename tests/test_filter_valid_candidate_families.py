import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]


class FilterCandidatesTest(unittest.TestCase):
    def test_a_name_that_starts_with_a_quote_keeps_the_rows_after_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            header = "interpro_id\tprotein_count\tshort_name\tdb\tdbkey\tname\n"
            (tmp / "interpro.tsv").write_text(
                header
                + 'IPR000001\t9\ta\tPFAM\tPF00001\t"Winged" helix\n'
                + 'IPR000002\t9\tb\tPFAM\tPF00002\t"open\n'
                + "IPR000003\t9\tc\tPFAM\tPF00003\tplain\n"
            )
            (tmp / "pfam_metadata.tsv").write_text(
                "id\tnum_proteins\nPF00001\t30\nPF00002\t31\nPF00003\t32\n"
            )
            subprocess.run(
                [sys.executable, REPO / "bin/filter_valid_candidate_families.py"]
                + [tmp / "interpro.tsv", tmp / "out.tsv"]
                + ["--metadata", tmp / "pfam_metadata.tsv"],
                check=True,
            )
            rows = (tmp / "out.tsv").read_text().splitlines()[1:]
            self.assertEqual(
                [row.split("\t")[:2] for row in rows],
                [["IPR000001", "30"], ["IPR000002", "31"], ["IPR000003", "32"]],
            )


if __name__ == "__main__":
    unittest.main()
