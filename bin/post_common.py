#!/usr/bin/env python3
"""Shared helpers for the POST modules: alignment discovery, universe verification, ID resolution.

This is a library, not a CLI. Nextflow puts bin/ on PATH but not on PYTHONPATH, so the modules
that use it stage this file as a `path` input and prepend $PWD to PYTHONPATH in their script block.

Biopython reads the Stockholm files only, and is imported there: most callers read `members.tsv` and
`originals.tsv` instead of alignments, and their containers do not ship it.
"""

import csv
import functools
import gzip
import hashlib
import re
import sys
from pathlib import Path

from benchmark_ids import fasta_records, resolve, sha1_of, table_rows


# POST is tool-agnostic, so it cannot assume an output extension. This list is the union of what
# the reference tools emit; anything outside it is not treated as an alignment. An earlier version
# filtered on `.fasta.gz` alone, which matched nothing from either reference tool (they write
# `.faa` / `.fas.gz`) and silently tagged every curated family "vanished".
_PLAIN_EXTENSIONS = (
    ".clipkit",
    ".fasta",
    ".faa",
    ".fas",
    ".afa",
    ".aln",
    ".sto",
)
KNOWN_ALIGNMENT_EXTENSIONS = (
    *(f"{extension}.gz" for extension in _PLAIN_EXTENSIONS),
    *_PLAIN_EXTENSIONS,
)

LOW_COVERAGE_WARNING_FRACTION = 0.1


def open_text(path):
    # By content: modules stage a user's file under a fixed name, which drops its .gz.
    with Path(path).open("rb") as handle:
        gzipped = handle.read(2) == b"\x1f\x8b"
    return gzip.open(path, "rt") if gzipped else Path(path).open()


def strip_known_extension(filename):
    """Family name from a filename, matching the longest known extension first.

    `Path.stem` is wrong here: it would turn `PF00001.fasta.gz` into `PF00001.fasta`. The
    extension list is ordered longest-first so the double extensions are tried before `.gz`.
    """
    for ext in KNOWN_ALIGNMENT_EXTENSIONS:
        if filename.endswith(ext):
            return filename[: -len(ext)]
    return Path(filename).stem


def discover_alignment_files(folder):
    folder = Path(folder)
    return sorted(
        path
        for path in folder.iterdir()
        if path.is_file()
        and any(path.name.endswith(ext) for ext in KNOWN_ALIGNMENT_EXTENSIONS)
    )


def sniff_alignment_format(path):
    """Detect Stockholm vs FASTA by content, falling back to the extension.

    Content wins over the filename because NCBIFAM ships both formats under the same `.SEED`
    extension -- trusting the extension there misparses half the database.
    """
    path = Path(path)
    with open_text(path) as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            if line.startswith("# STOCKHOLM"):
                return "stockholm"
            if line.startswith(">"):
                return "fasta"
            break
    return "stockholm" if path.name.endswith((".sto", ".sto.gz")) else "fasta"


def iter_alignment_records(path):
    """Yield (id, aligned sequence) of every record, both as text."""
    fmt = sniff_alignment_format(path)
    with open_text(path) as handle:
        if fmt == "stockholm":
            from Bio import AlignIO

            for alignment in AlignIO.parse(handle, "stockholm"):
                for record in alignment:
                    yield record.id, str(record.seq)
        else:
            yield from fasta_records(handle)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@functools.lru_cache(maxsize=None)
def verify_universe_checksum(universe_fasta, checksum_file):
    """Abort unless the universe FASTA is the one these results claim to be scored against.

    Raises SystemExit on mismatch. Every result table records this checksum, which is what stops a
    samplesheet from being scored against a *different* PRE universe than the tool actually ran on
    -- a mistake that produces plausible-looking numbers rather than an error.
    """
    expected = Path(checksum_file).read_text().strip().split()[0]
    observed = sha256_file(universe_fasta)
    if observed != expected:
        raise SystemExit(
            "Universe checksum mismatch: "
            f"{universe_fasta} sha256 is {observed}, "
            f"but {checksum_file} contains {expected}"
        )
    return observed


def read_sequence_hashes(fasta):
    """{id: seq_sha1} of a FASTA; aborts on a repeated id."""
    hashes = {}
    for record_id, sequence in iter_alignment_records(fasta):
        if record_id in hashes:
            raise SystemExit(f"Repeated id in {fasta}: {record_id}")
        hashes[record_id] = sha1_of(sequence)
    return hashes


def examples(ids):
    return ", ".join(sorted(ids)[:5])


def read_metadata_rows(metadata_file):
    with Path(metadata_file).open(newline="") as handle:
        return list(csv.DictReader(handle))


def scan_family_files(sampled_fasta_dir):
    """Index sampled family FASTAs as {db: {family: path}}.

    Raises ValueError on two files with the same family basename in one database: the metadata maps
    (db, dbkey) to exactly one file, and a duplicate makes that mapping ambiguous. Failing here is
    deliberate -- picking one arbitrarily would score a tool against the wrong curated family.
    """
    by_db = {}
    root = Path(sampled_fasta_dir)
    for db_dir in sorted(path for path in root.iterdir() if path.is_dir()):
        db = db_dir.name.lower()
        by_db[db] = {}
        for path in discover_alignment_files(db_dir):
            family = strip_known_extension(path.name)
            if family in by_db[db]:
                raise ValueError(
                    f"Duplicate sampled family basename {family!r} in {db_dir}; "
                    "exact metadata mapping would be ambiguous"
                )
            by_db[db][family] = path
    return by_db


def family_files_from_metadata(sampled_fasta_dir, metadata_file):
    """Pair each metadata row with its sampled FASTA, as (db, family, path, row).

    Families in the metadata with no matching FASTA are warned about, not fatal: a database release
    can list a family whose alignment it does not ship. Deduplicates on (db, dbkey) because one
    curated family can be reached through several InterPro entries.
    """
    scanned = scan_family_files(sampled_fasta_dir)
    rows = read_metadata_rows(metadata_file)
    family_files = []
    missing = []
    seen = set()

    for row in rows:
        db = row.get("db", "").strip().lower()
        family = row.get("dbkey", "").strip()
        if not db or not family:
            continue
        key = (db, family)
        if key in seen:
            continue
        seen.add(key)
        path = scanned.get(db, {}).get(family)
        if path is None:
            missing.append(f"{db}/{family}")
            continue
        family_files.append((db, family, path, row))

    if missing:
        print(
            "Warning: metadata families without exact sampled FASTA matches: "
            + ", ".join(missing),
            file=sys.stderr,
        )

    return family_files


@functools.lru_cache(maxsize=None)
def read_merges(path):
    """{merged family: [source families]} of a `merged_family<TAB>members` table, members by comma."""
    with open_text(path) as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        if not {"merged_family", "members"} <= set(reader.fieldnames or ()):
            raise SystemExit(
                "merged_families needs a header with the columns merged_family and members"
            )
        merges = {}
        for row in reader:
            sources = [name for name in (row["members"] or "").split(",") if name]
            if not row["merged_family"] or not sources:
                raise SystemExit(
                    f"merged_families line {reader.line_num} names no merged family or no members"
                )
            if row["merged_family"] in merges:
                raise SystemExit(
                    f"merged_families lists {row['merged_family']!r} twice"
                )
            merges[row["merged_family"]] = sources
    return merges


def merge_of(family, merges):
    """The merge that built a family, or None. An iterative tool may build several from one merge,
    named `<merged family>_<n>`."""
    if family in merges:
        return family
    stem = re.sub(r"_[0-9]+$", "", family)
    return stem if stem != family and stem in merges else None


MEMBER_FIELDS = [
    "file",
    "raw_id",
    "status",
    "universe_id",
    "source_type",
    "candidates",
]
ORIGINAL_FIELDS = [
    "db_layer",
    "family",
    "universe_id",
    "parent_id",
    "ungapped_len",
    "in_input_fasta",
]
CLUSTER_FIELDS = ["cluster", "universe_id"]
# The one row of an MSA file without records, which still counts as a (memberless) family.
NO_RECORDS = "no_records"


def write_members(path, files, registry):
    """Resolve every MSA record once; return the rows written, one per record in file order."""
    rows = []
    for file in files:
        n_before = len(rows)
        bare = set()
        for raw_id, sequence in iter_alignment_records(file):
            # A truncated file ends in a bare header, which would count as a recovered member.
            if not sequence:
                bare.add(raw_id)
            resolution = resolve(raw_id, registry, sequence)
            uid = resolution.universe_id
            rows.append(
                {
                    "file": file.name,
                    "raw_id": raw_id,
                    "status": resolution.status,
                    "universe_id": uid or "",
                    "source_type": registry.rows[uid]["source_type"] if uid else "",
                    "candidates": ""
                    if uid
                    else ",".join(sorted(resolution.candidates)),
                }
            )
        if bare:
            raise SystemExit(
                f"{file.name}: {len(bare)} records without a sequence: {examples(bare)}"
            )
        if len(rows) == n_before:
            rows.append({"file": file.name, "status": NO_RECORDS})
    _write_table(path, MEMBER_FIELDS, rows)
    return [row for row in rows if row["status"] != NO_RECORDS]


def write_originals(path, sampled_fasta_dir, metadata, registry, input_ids=None):
    """One row per member of every curated family, in metadata order."""
    rows = []
    for db_layer, family, file, _row in family_files_from_metadata(
        sampled_fasta_dir, metadata
    ):
        members = {}
        for raw_id, sequence in iter_alignment_records(file):
            resolution = resolve(raw_id, registry, sequence)
            if resolution.universe_id is None:
                raise SystemExit(
                    f"Could not resolve {raw_id} of {file}: {resolution.status} "
                    f"({examples(resolution.candidates)})"
                )
            members[resolution.universe_id] = registry.rows[resolution.universe_id]
        for uid, row in members.items():
            rows.append(
                {
                    "db_layer": db_layer,
                    "family": family,
                    "universe_id": uid,
                    "parent_id": row.get("parent_id", ""),
                    "ungapped_len": row.get("ungapped_len", ""),
                    "in_input_fasta": ""
                    if input_ids is None
                    else int(uid in input_ids),
                }
            )
        if not members:
            rows.append({"db_layer": db_layer, "family": family})
    _write_table(path, ORIGINAL_FIELDS, rows)


def write_starting_clusters(path, clustering, min_cluster_size, registry):
    """Write the sequences of the initial clusters of the minimum size or more, one per row.

    Reads MMseqs2's two columns, representative and member. Whole FASTA headers in quotes, as
    `createtsv --full-header` writes them, count by their first word. The size is the number of
    distinct names, resolved or not. Returns one resolution per name of the table.
    """
    clusters = {}
    with open_text(clustering) as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            fields = [field.strip().strip('"').split() for field in line.split("\t")]
            if len(fields) != 2 or not all(fields):
                raise SystemExit(
                    f"initial_clustering line {number} needs two columns, separated by a tab"
                )
            clusters.setdefault(fields[0][0], set()).add(fields[1][0])
    resolutions = {
        name: resolve(name, registry) for name in set().union(*clusters.values())
    }
    rows = [
        {"cluster": cluster, "universe_id": uid}
        for cluster, names in clusters.items()
        if len(names) >= min_cluster_size
        for uid in sorted({resolutions[name].universe_id for name in names} - {None})
    ]
    _write_table(path, CLUSTER_FIELDS, rows)
    return resolutions


def read_starting_clusters(path):
    """The sequences in any initial cluster of the minimum size."""
    return {row["universe_id"] for row in _read_table(path)}


def _write_table(path, fieldnames, rows):
    with Path(path).open("w", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(fieldnames)
        writer.writerows([row.get(name, "") for name in fieldnames] for row in rows)


def _read_table(path):
    with Path(path).open(newline="") as handle:
        return table_rows(handle)


# Cached for score_run.py, which runs every scoring script in one process.
@functools.lru_cache(maxsize=None)
def load_generated_families(members_tsv):
    """One dict per MSA file, in file order: `family`, `file`, its `rows` and resolved `members`."""
    families = {}
    for row in _read_table(members_tsv):
        family = families.get(row["file"])
        if family is None:
            family = families[row["file"]] = {
                "family": strip_known_extension(row["file"]),
                "file": row["file"],
                "rows": [],
                "members": set(),
            }
        if row["status"] != NO_RECORDS:
            family["rows"].append(row)
        if row["universe_id"]:
            family["members"].add(row["universe_id"])
    return list(families.values())


@functools.lru_cache(maxsize=None)
def load_original_families(originals_tsv):
    """One dict per curated family, in metadata order: `db_layer`, `family`, `rows`, `members`."""
    families = {}
    for row in _read_table(originals_tsv):
        family = families.setdefault(
            (row["db_layer"], row["family"]),
            {
                "db_layer": row["db_layer"],
                "family": row["family"],
                "rows": [],
                "members": set(),
            },
        )
        if row["universe_id"]:
            family["rows"].append(row)
            family["members"].add(row["universe_id"])
    return list(families.values())


def rejected_rows(rows, status):
    return [
        {
            "raw_id": row["raw_id"],
            "candidates": row["candidates"],
            "reason": f"use_case:{strip_known_extension(row['file'])}:{status}",
        }
        for row in rows
        if row["status"] == status
    ]


def write_rejected(path, rows):
    with Path(path).open("w", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["raw_id", "candidates", "reason"], delimiter="\t"
        )
        writer.writeheader()
        writer.writerows(rows)


def id_fractions(n_raw, members, unmapped, ambiguous, registry):
    universe_size = len(registry.rows)
    return (
        len(unmapped) / n_raw if n_raw else 0.0,
        len(ambiguous) / n_raw if n_raw else 0.0,
        len(members) / universe_size if universe_size else 0.0,
    )


def gate_ids(args, unmapped_fraction, ambiguous_fraction, source=""):
    # Fail the run rather than report. An unresolved ID does not raise on its own -- it just
    # quietly shrinks a set and drags the score toward zero, which is indistinguishable from a tool
    # that genuinely reconstructed nothing. These two gates are what turn that silence into an error.
    if unmapped_fraction > args.max_unmapped_fraction:
        raise SystemExit(
            f"{source}unmapped_fraction {unmapped_fraction:.6f} exceeds "
            f"max_unmapped_fraction {args.max_unmapped_fraction:.6f}"
        )
    if ambiguous_fraction > args.max_ambiguous_fraction:
        raise SystemExit(
            f"{source}ambiguous_fraction {ambiguous_fraction:.6f} exceeds "
            f"max_ambiguous_fraction {args.max_ambiguous_fraction:.6f}"
        )

    if unmapped_fraction:
        print(
            f"Warning: {source}unmapped_fraction={unmapped_fraction:.6f}",
            file=sys.stderr,
        )
    if ambiguous_fraction:
        print(
            f"Warning: {source}ambiguous_fraction={ambiguous_fraction:.6f}",
            file=sys.stderr,
        )


def warn_and_gate(args, unmapped_fraction, ambiguous_fraction, universe_coverage):
    gate_ids(args, unmapped_fraction, ambiguous_fraction)
    if universe_coverage < LOW_COVERAGE_WARNING_FRACTION:
        print(
            f"Warning: universe_coverage={universe_coverage:.6f} is low; "
            "confirm msa_dir points at full-family MSAs, not seed MSAs",
            file=sys.stderr,
        )
    if (
        args.min_universe_coverage is not None
        and universe_coverage < args.min_universe_coverage
    ):
        raise SystemExit(
            f"universe_coverage {universe_coverage:.6f} is below "
            f"min_universe_coverage {args.min_universe_coverage:.6f}"
        )
