import re
import unittest
from pathlib import Path

MODULES = sorted((Path(__file__).resolve().parent.parent / "modules/local").glob("download_*/main.nf"))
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
                self.assertRegex(line, r"'\$\{params\.\w+_latest_link\}'\s*$", f"{path.parent.name}: link not single-quoted")
        self.assertEqual(calls, 7)  # InterPro fetches two links


if __name__ == "__main__":
    unittest.main()
