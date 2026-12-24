#!/usr/bin/env python3
"""Concatenate curated family sequences with the decoys to form the benchmark universe.

Emits the universe FASTA, the registry extended with decoy rows, and the sha256 that pins every
downstream result to this exact universe.

Deduplicates by name and by sequence: a decoy identical to a curated sequence would be scored as a
false positive when a tool correctly recruits it. Removals are logged rather than silently dropped.
Decoys get opaque `universe_id`s numbered after the families', in sorted `source_id` order.
"""

import argparse
import csv
import hashlib
import io
import re
from pathlib import Path

from Bio import SeqIO


MAX_UNIVERSE_IDS = 9_999_999
UNIVERSE_ID_PATTERN = re.compile(r"^bm(\d{7})$")

REGISTRY_COLUMNS = [
    "universe_id",
    "source_id",
    "parent_id",
    "source_type",
    "db_layer",
    "family",
    "coords",
    "ungapped_len",
    "seq_sha1",
]

COORD_PATTERNS = (
    re.compile(r"/(\d+)-(\d+)$"),
    re.compile(r"_(\d+)_(\d+)$"),
)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Combine family and decoy FASTA files, removing duplicates."
    )
    parser.add_argument(
        "--families_fasta",
        type=str,
        required=True,
        help="Path to the families FASTA file.",
    )
    parser.add_argument(
        "--decoys_fasta", type=str, required=True, help="Path to the decoys FASTA file."
    )
    parser.add_argument(
        "--combined_fasta",
        type=str,
        required=True,
        help="Path to the output combined FASTA file.",
    )
    parser.add_argument(
        "--id_registry",
        type=str,
        required=True,
        help="Path to the family id_registry.tsv.",
    )
    parser.add_argument(
        "--output_registry",
        type=str,
        required=True,
        help="Path to the updated id_registry.tsv.",
    )
    parser.add_argument(
        "--universe_sha256", type=str, required=True, help="Path to universe.sha256."
    )
    parser.add_argument(
        "--log_file",
        type=str,
        default="combined_decoy_log.txt",
        help="Path to the log file.",
    )
    return parser.parse_args()


def clean_id(seq_id: str) -> str:
    return seq_id.translate(str.maketrans(".|=", "___"))


def ungap(seq: str) -> str:
    return str(seq).replace("-", "").replace(".", "").upper()


def sha1_of(seq: str) -> str:
    return hashlib.sha1(ungap(seq).encode()).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def split_parent_coords(universe_id: str):
    current = universe_id
    coords = []
    while True:
        for pattern in COORD_PATTERNS:
            match = pattern.search(current)
            if match:
                coords.append(f"{match.group(1)}-{match.group(2)}")
                current = pattern.sub("", current)
                break
        else:
            break
    return current, ",".join(reversed(coords)) if coords else "-"


def decoy_parent_id(cleaned_id: str) -> str:
    for prefix in ("sp", "tr"):
        marker = f"{prefix}_"
        if cleaned_id.startswith(marker):
            remainder = cleaned_id[len(marker) :]
            if "_" in remainder:
                return remainder.split("_", 1)[0]
    parent_id, _ = split_parent_coords(cleaned_id)
    return parent_id


def read_registry(path: Path):
    comments = []
    data_lines = []
    for line in path.read_text().splitlines():
        if line.startswith("#"):
            comments.append(line)
        elif line.strip():
            data_lines.append(line)

    rows = []
    if data_lines:
        rows = list(csv.DictReader(io.StringIO("\n".join(data_lines)), delimiter="\t"))
    return comments, rows


def write_registry(path: Path, comments, rows):
    with open(path, "w", newline="") as handle:
        for comment in comments:
            handle.write(f"{comment}\n")
        writer = csv.DictWriter(handle, fieldnames=REGISTRY_COLUMNS, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


def decoy_registry_row(universe_id: str, source_id: str, seq: str):
    return {
        "universe_id": universe_id,
        "source_id": source_id,
        "parent_id": decoy_parent_id(source_id),
        "source_type": "decoy",
        "db_layer": "-",
        "family": "-",
        "coords": "-",
        "ungapped_len": str(len(ungap(seq))),
        "seq_sha1": sha1_of(seq),
    }


def combine_fastas(
    families_fasta,
    decoys_fasta,
    combined_fasta,
    id_registry,
    output_registry,
    universe_sha256,
    log_file,
):
    comments, registry_rows = read_registry(Path(id_registry))
    registry_by_id = {}
    for row in registry_rows:
        if row["universe_id"] in registry_by_id:
            raise ValueError(f"Repeated universe_id in registry: {row['universe_id']}")
        registry_by_id[row["universe_id"]] = row

    family_sequences = {}
    seq_to_name = {}
    seq_to_source = {}
    duplicate_family_names = []
    duplicate_decoy_names = []
    decoy_sequence_leaks = []
    duplicate_decoy_sequences = []
    decoys = {}
    decoy_raw_ids = {}
    decoy_parent_candidates = set()

    def add_family_record(name, seq):
        if name in family_sequences:
            duplicate_family_names.append(name)
            return False

        family_sequences[name] = seq
        seq_to_name.setdefault(seq, name)
        seq_to_source.setdefault(seq, "family")
        return True

    def add_decoy_record(name, seq):
        if name in decoys or name in family_by_source:
            duplicate_decoy_names.append(name)
            return False
        if seq in seq_to_name:
            duplicate = (name, seq_to_name[seq])
            if seq_to_source[seq] == "family":
                decoy_sequence_leaks.append(duplicate)
            else:
                duplicate_decoy_sequences.append(duplicate)
            return False

        decoys[name] = seq
        seq_to_name[seq] = name
        seq_to_source[seq] = "decoy"
        return True

    kept_family_rows = []
    mismatched = set()
    for record in SeqIO.parse(families_fasta, "fasta"):
        seq = ungap(str(record.seq))
        row = registry_by_id.get(record.id, {})
        # Before the name dedup, which would hide a second sequence under one id.
        if row.get("source_type") != "family" or row["seq_sha1"] != sha1_of(seq):
            mismatched.add(record.id)
        elif add_family_record(record.id, seq):
            kept_family_rows.append(row)
    if mismatched:
        raise ValueError(
            "Family FASTA records without a family row of the same sequence in "
            f"id_registry.tsv: {', '.join(sorted(mismatched)[:20])}"
        )

    family_numbers = []
    for row in kept_family_rows:
        match = UNIVERSE_ID_PATTERN.match(row["universe_id"])
        if not match or not row.get("source_id"):
            raise ValueError(
                "Family registry is not version 2 (opaque universe_id and source_id): "
                f"{row['universe_id']}"
            )
        family_numbers.append(int(match.group(1)))
    # One curated alignment may hold several sequences under one id, so a source id is not unique.
    family_by_source = {}
    for row in kept_family_rows:
        family_by_source.setdefault(row["source_id"], {})[row["seq_sha1"]] = row
    family_parent_ids = {
        row["parent_id"]
        for row in kept_family_rows
        if row.get("parent_id") not in (None, "-", "")
    }

    for record in SeqIO.parse(decoys_fasta, "fasta"):
        name = clean_id(record.id)
        seq = ungap(str(record.seq))
        # A cleaned id names one sequence: among decoys and against the families' source ids.
        same_id = family_by_source.get(name)
        if same_id and sha1_of(seq) not in same_id:
            family = next(iter(same_id.values()))
            raise ValueError(
                f"Decoy {record.id!r} and family sequence {family['universe_id']} share the "
                f"cleaned id {name!r} but differ in sequence"
            )
        if name in decoy_raw_ids and decoy_raw_ids[name][1] != seq:
            raise ValueError(
                f"Decoys {decoy_raw_ids[name][0]!r} and {record.id!r} share the cleaned id "
                f"{name!r} but differ in sequence"
            )
        decoy_raw_ids.setdefault(name, (record.id, seq))
        # A decoy with a family's sequence is dropped below, so its parent cannot leak.
        if seq_to_source.get(seq) != "family":
            decoy_parent_candidates.add(decoy_parent_id(name))
        add_decoy_record(name, seq)

    parent_overlap = family_parent_ids & decoy_parent_candidates
    if parent_overlap:
        overlap = ", ".join(sorted(parent_overlap)[:20])
        raise ValueError(
            "Decoy parent_id overlaps family parent_id; refusing to build leaked universe. "
            f"Overlapping parent_id values: {overlap}"
        )

    first_decoy = max(family_numbers, default=0) + 1
    if first_decoy + len(decoys) - 1 > MAX_UNIVERSE_IDS:
        raise ValueError(f"The universe exceeds the {MAX_UNIVERSE_IDS} universe ids")
    decoy_rows = [
        decoy_registry_row(f"bm{number:07d}", name, decoys[name])
        for number, name in enumerate(sorted(decoys), start=first_decoy)
    ]

    combined_fasta = Path(combined_fasta)
    with open(combined_fasta, "w") as out_fasta:
        for name, seq in family_sequences.items():
            out_fasta.write(f">{name}\n{seq}\n")
        for row in decoy_rows:
            out_fasta.write(f">{row['universe_id']}\n{decoys[row['source_id']]}\n")

    write_registry(Path(output_registry), comments, kept_family_rows + decoy_rows)
    Path(universe_sha256).write_text(f"{sha256_file(combined_fasta)}\n")

    with open(log_file, "w") as log:
        if duplicate_family_names:
            log.write("Duplicate family names removed:\n")
            for name in duplicate_family_names:
                log.write(f"{name}\n")

        if duplicate_decoy_names:
            log.write("Duplicate decoy names removed:\n")
            for name in duplicate_decoy_names:
                log.write(f"{name}\n")

        if decoy_sequence_leaks:
            log.write(
                "Dropped decoy sequence identical to a family sequence (leakage):\n"
            )
            for name, original_name in decoy_sequence_leaks:
                log.write(f"{name}\tduplicate_of\t{original_name}\n")

        if duplicate_decoy_sequences:
            log.write("Duplicate decoy sequences removed:\n")
            for name, original_name in duplicate_decoy_sequences:
                log.write(f"{name}\tduplicate_of\t{original_name}\n")


if __name__ == "__main__":
    args = parse_args()
    combine_fastas(
        args.families_fasta,
        args.decoys_fasta,
        args.combined_fasta,
        args.id_registry,
        args.output_registry,
        args.universe_sha256,
        args.log_file,
    )
    print(f"Combined FASTA written to: {args.combined_fasta}")
    print(f"Registry written to: {args.output_registry}")
    print(f"Checksum written to: {args.universe_sha256}")
    print(f"Log written to: {args.log_file}")
