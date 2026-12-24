#!/usr/bin/env python3
"""CPU hours and wall time of one tool run, from its Nextflow trace file.

Without a trace the row is still written, with empty cells (not zero), so a comparison over
traced and untraced runs keeps every sample.
"""

import argparse
import csv
import re
import sys

COLUMNS = [
    "sample",
    "tool",
    "cpu_hours",
    "wall_hours",
    "n_completed",
    "n_failed",
    "n_cached",
    "n_incomplete",
    "n_other",
]
UNIT_SECONDS = {"d": 86400.0, "h": 3600.0, "m": 60.0, "s": 1.0, "ms": 0.001}
DURATION_PART = re.compile(r"(\d+(?:\.\d+)?)(ms|d|h|m|s)(?:\s+|$)")


def parse_duration(text):
    """Seconds of a Nextflow duration such as `1h 2m 3s`, `3.1s` or `350ms`; None for `-`."""
    text = text.strip()
    if text in ("", "-"):
        return None
    position, seconds = 0, 0.0
    while position < len(text):
        part = DURATION_PART.match(text, position)
        if not part:
            raise ValueError(f"not a Nextflow duration: {text!r}")
        seconds += float(part.group(1)) * UNIT_SECONDS[part.group(2)]
        position = part.end()
    return seconds


def parse_percent(text):
    """The number of a `%cpu` cell such as `17.2%`; None for `-`."""
    text = text.strip().rstrip("%")
    return None if text in ("", "-") else float(text)


def parse_epoch_ms(text):
    """Epoch milliseconds, or None for `-`; ValueError for a formatted date (it has no offset)."""
    text = text.strip()
    if text in ("", "-"):
        return None
    if not text.isdigit():
        raise ValueError(f"not epoch milliseconds: {text!r}")
    return int(text)


def summarise(rows):
    """Return the counts, CPU hours and wall hours of the trace rows (a list of dicts)."""
    counts = dict.fromkeys(("completed", "failed", "cached", "incomplete", "other"), 0)
    cpu_seconds, usable = 0.0, 0
    submits, completes, wall_ok = [], [], bool(rows)
    for row in rows:
        status = (row.get("status") or "").strip()
        if status == "CACHED":
            counts["cached"] += 1
            continue
        # A cached row repeats the timestamps of the run that made it, so it is left out of the span.
        times = []
        for column, values in (("submit", submits), ("complete", completes)):
            if column not in row:
                wall_ok = False
                continue
            try:
                value = parse_epoch_ms(row[column] or "-")
            except ValueError:
                wall_ok = False
                continue
            if value is None:
                wall_ok = False
                continue
            values.append(value)
            times.append(value)
        # The host clock was set back while the task ran, so no span over it is right.
        if len(times) == 2 and times[1] < times[0]:
            wall_ok = False
        if status == "COMPLETED":
            realtime = parse_duration(row.get("realtime") or "-")
            cpu = parse_percent(row.get("%cpu") or "-")
            if realtime is None or cpu is None:
                counts["incomplete"] += 1
            else:
                counts["completed"] += 1
                usable += 1
                cpu_seconds += realtime * cpu / 100
        elif status == "FAILED":
            counts["failed"] += 1
        else:
            counts["other"] += 1
    wall = None
    if wall_ok and submits and completes:
        wall = (max(completes) - min(submits)) / 3600000
    return counts, (cpu_seconds / 3600 if usable else None), wall


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--trace", help="Nextflow trace file (tab-separated); omit for none"
    )
    parser.add_argument("--sample", required=True)
    parser.add_argument("--tool", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    record = {"sample": args.sample, "tool": args.tool}
    if args.trace:
        with open(args.trace, newline="") as handle:
            reader = csv.DictReader(handle, delimiter="\t")
            if "status" not in (reader.fieldnames or []):
                sys.exit(
                    f"{args.trace}: no status column; is this a Nextflow trace file?"
                )
            try:
                counts, cpu_hours, wall_hours = summarise(list(reader))
            except ValueError as error:
                sys.exit(f"{args.trace}: {error}")
        record.update({f"n_{name}": count for name, count in counts.items()})
        record["cpu_hours"] = "" if cpu_hours is None else f"{cpu_hours:.4f}"
        record["wall_hours"] = "" if wall_hours is None else f"{wall_hours:.4f}"
    with open(args.output, "w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=COLUMNS, delimiter="\t", restval="")
        writer.writeheader()
        writer.writerow(record)


if __name__ == "__main__":
    main()
