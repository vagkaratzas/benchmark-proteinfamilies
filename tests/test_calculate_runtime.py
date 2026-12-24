#!/usr/bin/env python3

import csv
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "bin"))
import calculate_runtime  # noqa: E402

# A real trace: `nextflow run -resume` with conf/arms/trace.config, one failed task (errorStrategy
# ignore), two cached ones and three new ones. Cached rows keep the first run's timestamps.
TRACE = REPO / "assets" / "fixtures" / "trace" / "trace_resumed.txt"


class DurationTest(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(calculate_runtime.parse_duration("1h 2m 3s"), 3723)
        self.assertAlmostEqual(calculate_runtime.parse_duration("350ms"), 0.35)
        self.assertEqual(calculate_runtime.parse_duration("3.1s"), 3.1)
        self.assertEqual(calculate_runtime.parse_duration("1d 2h"), 93600)
        self.assertIsNone(calculate_runtime.parse_duration("-"))
        self.assertEqual(calculate_runtime.parse_percent("17.2%"), 17.2)
        self.assertIsNone(calculate_runtime.parse_percent("-"))

    def test_garbage_is_not_zero(self):
        for text in ("3 s", "1h2m", "soon"):
            with self.assertRaises(ValueError, msg=text):
                calculate_runtime.parse_duration(text)


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        self.tmp = Path(tmpdir.name)

    def run_script(self, trace=None, env=None):
        output = self.tmp / "runtime.tsv"
        command = [sys.executable, str(REPO / "bin" / "calculate_runtime.py")]
        command += ["--sample", "arm", "--tool", "pf", "--output", str(output)]
        if trace:
            command += ["--trace", str(trace)]
        result = subprocess.run(
            command, capture_output=True, text=True, env={**os.environ, **(env or {})}
        )
        if result.returncode:
            return result, None
        with output.open() as handle:
            return result, list(csv.DictReader(handle, delimiter="\t"))[0]

    def edited(self, edit):
        lines = TRACE.read_text().splitlines()
        header = lines[0].split("\t")
        rows = [dict(zip(header, line.split("\t"))) for line in lines[1:]]
        edit(rows)
        header = list(rows[0])
        path = self.tmp / "edited.txt"
        path.write_text(
            "\n".join(["\t".join(header)] + ["\t".join(r.values()) for r in rows])
            + "\n"
        )
        return path

    def test_real_trace(self):
        _, row = self.run_script(TRACE)
        # NEW (1..3): 2.3 s x 16.8 %, 2.3 s x 17.2 %, 2.5 s x 21.0 %.
        cpu = (2.3 * 0.168 + 2.3 * 0.172 + 2.5 * 0.21) / 3600
        self.assertAlmostEqual(float(row["cpu_hours"]), cpu, places=4)
        # Earliest submit of a row that is not cached to the latest complete: 2.493 s.
        self.assertAlmostEqual(float(row["wall_hours"]), 2.493 / 3600, places=4)
        counts = {
            name: row[f"n_{name}"]
            for name in ("completed", "failed", "cached", "incomplete", "other")
        }
        self.assertEqual(
            counts,
            dict(completed="3", failed="1", cached="2", incomplete="0", other="0"),
        )

    def test_cached_rows_are_out_of_the_span(self):
        # Their timestamps are 12 s older; counted, the span would be 14.5 s.
        _, row = self.run_script(TRACE)
        self.assertLess(float(row["wall_hours"]) * 3600, 3)

    def test_missing_realtime_or_cpu_is_counted_apart(self):
        def blank(rows):
            new = [r for r in rows if r["status"] == "COMPLETED"]
            new[0]["realtime"] = "-"
            new[1]["%cpu"] = "-"

        _, row = self.run_script(self.edited(blank))
        self.assertEqual((row["n_completed"], row["n_incomplete"]), ("1", "2"))
        self.assertAlmostEqual(float(row["cpu_hours"]), 2.5 * 0.21 / 3600, places=4)

    def test_a_row_cut_short_is_counted_as_incomplete(self):
        row = {"status": "COMPLETED", "submit": "1000", "complete": None}
        row |= {"realtime": None, "%cpu": None}
        counts, cpu_hours, wall_hours = calculate_runtime.summarise([row])
        self.assertEqual((counts["incomplete"], cpu_hours, wall_hours), (1, None, None))

    def test_wall_time_is_clock_independent(self):
        # Epoch fields give one span in any time zone.
        spans = {
            self.run_script(TRACE, {"TZ": tz})[1]["wall_hours"]
            for tz in ("UTC", "Europe/Athens", "America/New_York")
        }
        self.assertEqual(len(spans), 1)

    def test_a_task_that_ends_before_its_submit_leaves_wall_empty_but_keeps_cpu(self):
        def set_back(rows):
            new = [r for r in rows if r["status"] == "COMPLETED"]
            new[0]["complete"] = str(int(new[0]["submit"]) - 1)

        _, row = self.run_script(self.edited(set_back))
        self.assertEqual(row["wall_hours"], "")
        self.assertNotEqual(row["cpu_hours"], "")

    def test_a_task_without_a_completion_time_leaves_wall_empty_but_keeps_cpu(self):
        def aborted(rows):
            row = next(r for r in rows if r["status"] == "FAILED")
            row.update(status="ABORTED", complete="-")

        _, row = self.run_script(self.edited(aborted))
        self.assertEqual((row["wall_hours"], row["n_other"]), ("", "1"))
        self.assertNotEqual(row["cpu_hours"], "")

    def test_formatted_timestamps_leave_wall_empty_but_keep_cpu(self):
        # A local-time rendering across a clock rollback (the last task "starts" before the first).
        def formatted(rows):
            for r in rows:
                r["submit"] = "2026-10-25 02:59:59.100"
                r["complete"] = "2026-10-25 02:00:01.300"

        _, row = self.run_script(self.edited(formatted))
        self.assertEqual(row["wall_hours"], "")
        self.assertNotEqual(row["cpu_hours"], "")

    def test_trace_without_timestamp_columns(self):
        def drop(rows):
            for r in rows:
                del r["submit"], r["complete"]

        _, row = self.run_script(self.edited(drop))
        self.assertEqual(row["wall_hours"], "")
        self.assertNotEqual(row["cpu_hours"], "")

    def test_no_trace_gives_empty_cells_not_zero(self):
        _, row = self.run_script()
        self.assertEqual(row["sample"], "arm")
        self.assertEqual(
            {v for k, v in row.items() if k not in ("sample", "tool")}, {""}
        )

    def test_not_a_trace_fails(self):
        path = self.tmp / "other.txt"
        path.write_text("a\tb\n1\t2\n")
        result, _ = self.run_script(path)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no status column", result.stderr)


if __name__ == "__main__":
    unittest.main()
