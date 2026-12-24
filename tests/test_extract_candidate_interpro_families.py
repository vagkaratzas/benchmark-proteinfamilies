import gzip
import sys
import tempfile
import unittest
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))

import extract_candidate_interpro_families as candidates  # noqa: E402


def entry(ipr, attributes, body):
    return f'<interpro id="{ipr}" short_name="S&amp;T" {attributes}>\n{body}\n</interpro>\n'


MEMBERS = """<abstract>&lt;member_list&gt; <db_xref db="PFAM" dbkey="PF99999"/></abstract>
<member_list>
  <db_xref db="PFAM" dbkey="PF00001" name="a &gt; b"/>
  <db_xref db="SMART" dbkey="SM00001" name="other"/>
</member_list>
<external_doc_list><db_xref db="PFAM" dbkey="PF99998"/></external_doc_list>"""


class ExtractCandidatesTest(unittest.TestCase):
    def rows(self, xml):
        with tempfile.TemporaryDirectory() as tmp:
            source, ids, out = (Path(tmp) / name for name in ("x.gz", "ids", "out"))
            source.write_bytes(gzip.compress(xml.encode()))
            ids.write_text("IPR000001\nIPR000003\nIPR000004\nIPR000005\n")
            candidates.parse_interpro(source, ids, out)
            return out.read_text().splitlines()[1:]

    def test_only_member_signatures_of_listed_curated_families(self):
        xml = (
            "<interprodb>\n"
            + entry("IPR000001", 'type="Family" protein_count="7"', MEMBERS)
            + entry("IPR000002", 'type="Family"', MEMBERS)
            + entry("IPR000003", 'type="Domain"', MEMBERS)
            + entry("IPR000004", 'type="Family" is-llm="true"', MEMBERS)
            + entry("IPR000005", 'type="Family"', "<abstract/>")
            + "</interprodb>\n"
        )
        self.assertEqual(self.rows(xml), ["IPR000001\t7\tS&T\tPFAM\tPF00001\ta > b"])

    def test_a_cut_file_fails(self):
        with self.assertRaisesRegex(ValueError, "Not a complete InterPro XML"):
            self.rows("<interprodb>\n" + entry("IPR000001", 'type="Family"', MEMBERS))


if __name__ == "__main__":
    unittest.main()
