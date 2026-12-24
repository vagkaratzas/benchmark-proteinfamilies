#!/usr/bin/env python3
"""Split the single Pfam-A.seed Stockholm stream into one file per family.

Pfam ships every family concatenated in one (gzipped) file; the rest of the pipeline expects one
alignment file per family, like the other three databases. Streams rather than loading the file,
which is several GB uncompressed.
"""

import argparse
import gzip
import re
from pathlib import Path


ACCESSION_RE = re.compile(r"\n#=GF[ \t]+AC\b(.*)")
PFAM_ACCESSION_RE = re.compile(r"PF\d{5,}(\.\d+)?")
END = b"\n//\n"
CHUNK_BYTES = 1 << 24


def open_binary(path):
    if str(path).endswith(".gz"):
        return gzip.open(path)
    return Path(path).open("rb")


def write_entry(entry, output_dir, written):
    text = "\n" + entry.decode("utf-8")
    accessions = [value.strip() for value in ACCESSION_RE.findall(text)]
    if not accessions:
        raise ValueError("Pfam seed entry is missing a #=GF AC accession line")
    if len(accessions) > 1:
        raise ValueError(
            f"Pfam seed entry has two accessions: {accessions[0]} and {accessions[1]}"
        )
    accession = accessions[0]
    # The accession becomes a file name.
    if not PFAM_ACCESSION_RE.fullmatch(accession):
        raise ValueError(f"Not a Pfam accession: {accession!r}")
    family = accession.split(".")[0]
    if family in written:
        raise ValueError(
            f"Family id {family!r} names more than one Pfam seed entry: "
            f"{written[family]} and {accession}"
        )
    written[family] = accession
    (output_dir / f"{family}.sto").write_bytes(entry)


def split_seed(input_path, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    written = {}
    rest = b""

    with open_binary(input_path) as handle:
        while chunk := handle.read(CHUNK_BYTES):
            *entries, rest = (rest + chunk).split(END)
            for entry in entries:
                write_entry(entry + END, output_dir, written)

    if rest.strip():
        write_entry(rest, output_dir, written)
    return len(written)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Split Pfam-A.seed Stockholm entries into one .sto file per family."
    )
    parser.add_argument(
        "--input", required=True, help="Path to Pfam-A.seed or Pfam-A.seed.gz"
    )
    parser.add_argument(
        "--output-dir", required=True, help="Directory for PFxxxxx.sto files"
    )
    return parser.parse_args()


def main():
    args = parse_args()
    count = split_seed(Path(args.input), Path(args.output_dir))
    print(f"Wrote {count} Pfam seed alignment files to {args.output_dir}")


if __name__ == "__main__":
    main()
