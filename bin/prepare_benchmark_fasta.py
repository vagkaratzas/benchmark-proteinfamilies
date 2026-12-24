#!/usr/bin/env python3
"""Extract the sampled families' sequences from the four databases and record every ID.

Emits one FASTA per family, a combined FASTA, and -- the load-bearing output -- `id_registry.tsv`,
which maps every `universe_id` (the exact header written into the universe) to its `source_id`,
`parent_id`, `source_type`, `db_layer`, family, coordinates and sequence hash.

`universe_id`s are opaque (`bm0000001`, ...): tools read a trailing `/<start>-<end>` as a slice, or
rewrite it, so a source id in the universe could come back looking like another record's. The cleaned source id
is kept in `source_id`.

The registry is the single source of identity for the whole benchmark. POST never infers what a
sequence is from the text of an ID; it looks it up here. Anything not recorded at this step cannot
be recovered later.
"""

import argparse
import csv
import hashlib
import os
import re
from pathlib import Path

from Bio import AlignIO, SeqIO
from Bio.Seq import Seq
from Bio.SeqRecord import SeqRecord


REGISTRY_VERSION = 2
MAX_UNIVERSE_IDS = 9_999_999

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

SLASH_COORD_PATTERN = re.compile(r"/(\d+)-(\d+)$")

# The same filename rule as extract_db_metadata.py's DB_RULES, so the file whose records are
# counted for min_membership is the file extracted here.
DB_RULES = {
    "hamap": (".msa", lambda filename: os.path.splitext(filename)[0]),
    "ncbifam": (".SEED", lambda filename: filename.split(".")[0]),
    "panther": (".fasta", lambda filename: os.path.splitext(filename)[0]),
    "pfam": (".sto", lambda filename: os.path.splitext(filename)[0]),
}


def parse_args():
    parser = argparse.ArgumentParser(
        description="Prepare sampled family FASTAs, a combined FASTA, and an ID registry."
    )
    parser.add_argument(
        "--metadata_file", required=True, help="Path to the sampled_metadata.csv file"
    )
    parser.add_argument(
        "--db",
        action="append",
        required=True,
        metavar="NAME=PATH",
        help=(
            "Member database alignment folder as NAME=PATH, e.g. pfam=/path/to/pfam. "
            "Repeat once per database; databases skipped by the pipeline are simply absent."
        ),
    )
    parser.add_argument(
        "--output_folder", required=True, help="Output sampled FASTA dir"
    )
    parser.add_argument(
        "--updated_metadata_file",
        required=True,
        help="Path to output updated metadata file",
    )
    parser.add_argument(
        "--combined_fasta", required=True, help="Path to output combined FASTA"
    )
    parser.add_argument(
        "--id_registry", required=True, help="Path to output id_registry.tsv"
    )
    parser.add_argument(
        "--combined_db_sha256", required=True, help="Path to output combined_db.sha256"
    )
    parser.add_argument(
        "--log_file", default="log.txt", help="Path to the deduplication log"
    )
    parser.add_argument(
        "--seed",
        default=None,
        help="Optional PRE sampling seed to record in the registry header",
    )
    return parser.parse_args()


def get_db_path(db, paths):
    return paths.get(db.lower())


def family_files(folder: Path, db: str):
    extension, id_from_name = DB_RULES[db]
    files = {}
    for file in sorted(folder.iterdir()):
        if not (file.is_file() and file.name.endswith(extension)):
            continue
        family_id = id_from_name(file.name)
        if family_id in files:
            raise ValueError(
                f"Family id {family_id!r} matches more than one alignment file: "
                f"{files[family_id]} and {file}"
            )
        files[family_id] = file
    return files


def universe_id(number: int) -> str:
    return f"bm{number:07d}"


def detect_format(file_path: Path) -> str:
    with open(file_path, "r") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            if line.startswith(">"):
                return "fasta"
            if line.startswith("# STOCKHOLM"):
                return "stockholm"
            return "unknown"
    return "unknown"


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


def clean_id(seq_id: str) -> str:
    return seq_id.translate(str.maketrans(".|=", "___"))


# PRE strips only a trailing `/start-end`: curated alignments use no other coordinate form, and
# this is the *authoritative* record of what each sequence is. POST's resolver deliberately accepts
# more forms (`_start_end` too), because it is reconciling what a tool wrote, not recording truth.
# The asymmetry is intentional -- do not "unify" the two.
def split_parent_coords(universe_id: str):
    match = SLASH_COORD_PATTERN.search(universe_id)
    if not match:
        return universe_id, "-"
    return (
        SLASH_COORD_PATTERN.sub("", universe_id),
        f"{match.group(1)}-{match.group(2)}",
    )


def parse_records(input_file: Path, fmt: str):
    if fmt == "fasta":
        yield from SeqIO.parse(input_file, "fasta")
    elif fmt == "stockholm":
        yield from AlignIO.read(input_file, "stockholm")


def check_id_collision(seen, cleaned_id, seq, source_file):
    """Fail if the id names another sequence in another file.

    One curated alignment may repeat a header (NF040854 holds two trims of a protein): each of its
    sequences gets its own universe id.
    """
    sequences, files = seen.setdefault(cleaned_id, (set(), []))
    sequences.add(seq)
    if source_file not in files:
        files.append(source_file)
    if len(sequences) > 1 and len(files) > 1:
        raise ValueError(
            f"Cleaned id {cleaned_id!r} names two different sequences: "
            f"in {files[0]} and in {files[1]}"
        )


def convert_family(input_file: Path, fmt: str, seen_ids):
    """Cleaned, ungapped records of one family; source ids for now, renamed once all are known.

    `seen_ids` is shared by all families.
    """
    seen_seqs = set()
    records = []

    for record in parse_records(input_file, fmt):
        clean_seq = ungap(str(record.seq))
        cleaned_id = clean_id(record.id)

        # Before the sequence dedup, which would hide a collision on a record it drops.
        check_id_collision(seen_ids, cleaned_id, clean_seq, input_file)
        if clean_seq in seen_seqs:
            continue

        seen_seqs.add(clean_seq)
        records.append(SeqRecord(Seq(clean_seq), id=cleaned_id, description=""))

    return records


def record_key(record: SeqRecord):
    return record.id, str(record.seq)


def registry_row(universe_id: str, record: SeqRecord, db_layer: str, family: str):
    source_id = record.id
    seq = str(record.seq)
    parent_id, coords = split_parent_coords(source_id)
    return {
        "universe_id": universe_id,
        "source_id": source_id,
        "parent_id": parent_id,
        "source_type": "family",
        "db_layer": db_layer,
        "family": family,
        "coords": coords,
        "ungapped_len": str(len(ungap(seq))),
        "seq_sha1": sha1_of(seq),
    }


METADATA_DIGEST_NAME = "updated_sampled_metadata.csv"


def references_digest(metadata_file: Path, fasta_dir: Path) -> str:
    """sha256 over the sampled references: one `<path>\\t<sha256>` line per file, sorted by path.

    The metadata file counts under a fixed name and the FASTAs under `sampled_fasta/<relative path>`,
    so the digest does not depend on where the files sit when it is recomputed.
    """
    entries = [(METADATA_DIGEST_NAME, sha256_file(metadata_file))]
    for file in fasta_dir.rglob("*"):
        if file.is_file():
            relative = file.relative_to(fasta_dir).as_posix()
            entries.append((f"sampled_fasta/{relative}", sha256_file(file)))
    text = "".join(f"{name}\t{digest}\n" for name, digest in sorted(entries))
    return hashlib.sha256(text.encode()).hexdigest()


def write_registry(path: Path, rows, seed=None, references_sha256=None):
    with open(path, "w", newline="") as handle:
        handle.write(f"# registry_version={REGISTRY_VERSION}\n")
        if seed is not None:
            handle.write(f"# seed={seed}\n")
        if references_sha256 is not None:
            handle.write(f"# references_sha256={references_sha256}\n")
        writer = csv.DictWriter(handle, fieldnames=REGISTRY_COLUMNS, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


def parse_db_args(items):
    """Turn the repeated NAME=PATH arguments into the {db: folder} map the walk below expects."""
    db_paths = {}
    for item in items:
        name, sep, path = item.partition("=")
        if not sep or not name or not path:
            raise ValueError(f"--db expects NAME=PATH, got {item!r}")
        db_paths[name.lower()] = Path(path)
    return db_paths


def main():
    args = parse_args()

    db_paths = parse_db_args(args.db)

    output_base = Path(args.output_folder)
    updated_metadata = []
    families = []
    seen_ids = {}
    files_by_db = {
        db: family_files(path, db) for db, path in db_paths.items() if db in DB_RULES
    }

    with (
        open(args.metadata_file, newline="") as metadata_handle,
        open(args.log_file, "w") as log,
    ):
        reader = csv.DictReader(metadata_handle, delimiter=",")
        fieldnames = list(reader.fieldnames or [])
        if "protein_count" not in fieldnames:
            fieldnames.append("protein_count")

        log.write("Deduplication Report\n")
        log.write("====================\n")

        for row in reader:
            db = row["db"].lower()
            dbkey = row["dbkey"]
            ipr_id = row["interpro_id"]
            base_path = get_db_path(db, db_paths)

            if base_path is None or db not in DB_RULES:
                log.write(f"[SKIPPED] Unknown DB type '{db}' for IPR {ipr_id}\n")
                continue

            matching_file = files_by_db[db].get(dbkey)
            if not matching_file:
                # The database name, not base_path: the caller stages these directories under
                # generated names, so logging the path would make the report depend on staging.
                log.write(f"[NOT FOUND] {dbkey} in {db}\n")
                continue

            fmt = detect_format(matching_file)
            if fmt == "unknown":
                log.write(f"[SKIPPED] Unknown format for file {matching_file}\n")
                continue

            output_file = output_base / db / f"{dbkey}.faa"
            records = convert_family(matching_file, fmt, seen_ids)
            row["protein_count"] = len(records)
            updated_metadata.append(row)
            families.append((db, dbkey, output_file, records))
            log.write(
                f"[OK] Converted {dbkey} from {fmt.upper()} to {output_file} ({len(records)} unique)\n"
            )

        # Ids in sorted (db_layer, family, source_id) order, so the numbering does not depend on
        # the metadata row order; a record shared by two families keeps its first number.
        id_map = {}
        first_seen = {}
        for db, dbkey, *key in sorted(
            (db, dbkey, *record_key(record))
            for db, dbkey, _out, records in families
            for record in records
        ):
            key = tuple(key)
            if key not in id_map:
                id_map[key] = universe_id(len(id_map) + 1)
                first_seen[key] = (db, dbkey)
        if len(id_map) > MAX_UNIVERSE_IDS:
            raise ValueError(
                f"{len(id_map)} family sequences exceed the {MAX_UNIVERSE_IDS} universe ids"
            )

        records_by_id = {}
        seen_seqs = {}
        total_count = 0
        shared_ids = 0
        seq_dups = 0
        for db, dbkey, output_file, records in families:
            renamed = [
                SeqRecord(record.seq, id=id_map[record_key(record)], description="")
                for record in records
            ]
            if renamed:
                output_file.parent.mkdir(parents=True, exist_ok=True)
                with open(output_file, "w") as out_f:
                    SeqIO.write(renamed, out_f, "fasta")

            for record in records:
                total_count += 1
                key = record_key(record)
                uid = id_map[key]
                if (db, dbkey) != first_seen[key]:
                    shared_ids += 1
                    log.write(
                        f"Shared id {uid} ({record.id}) in {output_file.name} "
                        f"(first in {first_seen[key][1]}.faa)\n"
                    )
                    continue
                seq = str(record.seq)
                if seq in seen_seqs:
                    seq_dups += 1
                    log.write(
                        f"Duplicate sequence retained with distinct name: {uid} ({record.id}) "
                        f"in {output_file.name} (same as {seen_seqs[seq]})\n"
                    )
                else:
                    seen_seqs[seq] = uid
                records_by_id[uid] = registry_row(uid, record, db, dbkey), record

        with open(args.updated_metadata_file, "w", newline="") as out_meta:
            writer = csv.DictWriter(out_meta, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(updated_metadata)

        ordered = [records_by_id[uid] for uid in sorted(records_by_id)]
        combined_fasta = Path(args.combined_fasta)
        with open(combined_fasta, "w") as out_fasta:
            SeqIO.write(
                [
                    SeqRecord(record.seq, id=row["universe_id"], description="")
                    for row, record in ordered
                ],
                out_fasta,
                "fasta",
            )

        digest = references_digest(Path(args.updated_metadata_file), output_base)
        write_registry(
            Path(args.id_registry), [row for row, _ in ordered], args.seed, digest
        )
        Path(args.combined_db_sha256).write_text(f"{sha256_file(combined_fasta)}\n")

        log.write("\nSummary:\n")
        log.write(f"Total sequences found: {total_count}\n")
        log.write(
            f"Shared ids (same cleaned id and sequence in two families): {shared_ids}\n"
        )
        log.write(f"Duplicates by sequence (logged only): {seq_dups}\n")
        log.write(f"Unique sequences written: {len(ordered)}\n")
        log.write(f"Final deduplicated FASTA written to: {combined_fasta}\n")

    print(f"[DONE] Sampled FASTA written to {output_base}")
    print(f"[DONE] Combined FASTA written to {args.combined_fasta}")
    print(f"[DONE] Registry written to {args.id_registry}")


if __name__ == "__main__":
    main()
