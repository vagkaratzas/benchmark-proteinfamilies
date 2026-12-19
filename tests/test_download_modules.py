import re
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MODULES = sorted((REPO / "modules/local").glob("download_*/main.nf"))
FLAGS = "--proto '=https,file' --proto-redir '=https'"


class DownloadScripts(unittest.TestCase):
    def test_every_curl_call_limits_protocols_and_quotes_its_link(self):
        self.assertEqual(len(MODULES), 6)
        calls = 0
        for path in MODULES:
            for line in path.read_text().splitlines():
                if not re.match(r"\s*curl ", line):
                    continue
                calls += 1
                self.assertIn(FLAGS, line, f"{path.parent.name}: {line.strip()}")
                self.assertRegex(
                    line,
                    r"'\$\{params\.\w+_latest_link\}'\s*$",
                    f"{path.parent.name}: link not single-quoted",
                )
        self.assertEqual(calls, 7)  # InterPro fetches two links

    def test_two_files_of_one_name_in_an_archive_are_not_flattened(self):
        for db, name in (
            ("hamap", "MF_00001.msa"),
            ("ncbifam", "NF000001.1.SEED"),
            ("panther", "PTHR00001.fasta"),
        ):
            script = (REPO / f"modules/local/download_{db}/main.nf").read_text()
            # The steps between unpacking and clean-up, as Nextflow writes them into .command.sh.
            steps = re.search(r"-C extract\n(.*?)\n\s*rm -rf extract", script, re.S)
            steps = steps.group(1).replace("\\\\", "\\").replace("\\$", "$")
            target = re.search(r"-exec mv \{\} (\w+)/", steps).group(1)
            for folders, code in ((("a", "b"), 1), (("a",), 0)):
                with self.subTest(db=db, folders=folders):
                    with tempfile.TemporaryDirectory() as tmp:
                        (Path(tmp) / target).mkdir()
                        for folder in folders:
                            path = Path(tmp) / "extract" / folder / name
                            path.parent.mkdir(parents=True)
                            path.write_text(folder)
                        result = subprocess.run(
                            ["bash", "-ue", "-c", steps],
                            cwd=tmp,
                            capture_output=True,
                            text=True,
                        )
                        self.assertEqual(result.returncode, code, result.stderr)
                        for folder in folders if code else ():
                            self.assertIn(f"extract/{folder}/{name}", result.stderr)


if __name__ == "__main__":
    unittest.main()
