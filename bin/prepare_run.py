#!/usr/bin/env python3
"""Resolve one samplesheet row's MSAs once, for every scoring module, or fail the row.

Writes `members.tsv` (one row per MSA record) and `originals.tsv` (one per curated family member).
The scoring modules read these two and no alignment, so a row rejected here publishes no score file.
"""

import argparse
import shutil
import sys
import tarfile
from pathlib import Path

from benchmark_ids import load_registry
from post_common import (
    KNOWN_ALIGNMENT_EXTENSIONS,
    discover_alignment_files,
    examples,
    gate_ids,
    id_fractions,
    merge_of,
    read_merges,
    read_sequence_hashes,
    rejected_rows,
    strip_known_extension,
    verify_universe_checksum,
    warn_and_gate,
    write_members,
    write_originals,
    write_rejected,
    write_starting_clusters,
)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Flatten and check the MSAs of one tool run before scoring."
    )
    parser.add_argument(
        "--msas", required=True, help="MSA directory, or a .tar.gz of one."
    )
    parser.add_argument("--output_dir", required=True, help="Flat MSA folder to write.")
    parser.add_argument(
        "--input_fasta", default=None, help="Optional FASTA the tool consumed."
    )
    parser.add_argument(
        "--families_before",
        default=None,
        help="Optional families before merging, one file each: a directory, or a .tar.gz of one.",
    )
    parser.add_argument(
        "--merged_families", default=None, help="Optional table of merges."
    )
    parser.add_argument(
        "--initial_clustering",
        default=None,
        help="Optional clusters the families started from: representative and member, by tab.",
    )
    parser.add_argument(
        "--min_cluster_size",
        type=int,
        default=None,
        help="Smallest initial cluster the tool built a family from.",
    )
    parser.add_argument("--original_base_dir", required=True)
    parser.add_argument("--metadata", required=True)
    parser.add_argument("--id_registry", required=True)
    parser.add_argument("--pre_universe_fasta", required=True)
    parser.add_argument("--pre_universe_sha256", required=True)
    parser.add_argument("--max_unmapped_fraction", type=float, default=0.05)
    parser.add_argument("--max_ambiguous_fraction", type=float, default=0.01)
    parser.add_argument("--min_universe_coverage", type=float, default=None)
    return parser.parse_args()


def flat_members(members):
    """Map each file's flat name to its tar member.

    Accepts regular files only, all at the top level or all under one top directory. Names are
    checked as stored: extraction filters rewrite some bad ones instead of refusing them.
    """
    flat = {}
    parents = set()
    for member in members:
        parts = member.name.split("/")
        if member.isdir():
            if len(parts) > 1 or parts[0] in ("", ".."):
                raise SystemExit(f"Archive member not allowed: {member.name!r}")
            parents.add(parts[0])
            continue
        if not member.isreg():
            raise SystemExit(f"Archive member is not a regular file: {member.name!r}")
        if len(parts) > 2 or parts[0] in ("", "..") or parts[-1] in ("", ".", ".."):
            raise SystemExit(f"Archive member not allowed: {member.name!r}")
        parents.add(parts[0] if len(parts) == 2 else None)
        if parts[-1] in flat:
            raise SystemExit(f"Archive holds two members named {parts[-1]!r}")
        flat[parts[-1]] = member
    if len(parents) > 1:
        raise SystemExit(
            "Archive must hold all its files at the top level or all under one top directory"
        )
    return flat


def write_flat(msas, output_dir):
    output_dir.mkdir()
    if msas.is_dir():
        # Copied, not linked: a link's target is not mounted in the scoring containers.
        for path in discover_alignment_files(msas):
            shutil.copyfile(path, output_dir / path.name)
        return
    with tarfile.open(msas, "r:gz") as archive:
        flat = flat_members(archive.getmembers())
        archive.extractall(
            output_dir,
            members=[member.replace(name=name) for name, member in flat.items()],
            filter="data",
        )


def check_family_keys(files):
    seen = {}
    for path in files:
        family = strip_known_extension(path.name)
        if family in seen:
            raise SystemExit(
                f"MSA files {seen[family]!r} and {path.name!r} both name family {family!r}"
            )
        seen[family] = path.name


def check_input_fasta(input_fasta, registry):
    """Ids repeat across PRE runs, so only the sequences show the tool used this universe."""
    hashes = read_sequence_hashes(input_fasta)
    if not hashes:
        raise SystemExit("input_fasta holds no sequences")
    unknown = set(hashes) - set(registry.rows)
    if unknown:
        raise SystemExit(
            f"input_fasta: {len(unknown)} ids are not in the universe: {examples(unknown)}"
        )
    changed = {
        uid for uid, sha1 in hashes.items() if registry.rows[uid]["seq_sha1"] != sha1
    }
    if changed:
        raise SystemExit(
            f"input_fasta: {len(changed)} sequences differ from the universe's: "
            f"{examples(changed)}"
        )
    return set(hashes)


def prepare_before(args, registry, input_ids):
    """Write `members_before.tsv`: the families the tool had before it merged or removed any."""
    source = "families_before_merging: "
    merges = read_merges(args.merged_families) if args.merged_families else {}
    sources = {name for names in merges.values() for name in names}
    output_dir = Path("families_before")
    write_flat(Path(args.families_before), output_dir)
    files = discover_alignment_files(output_dir)
    check_family_keys(files)
    names = {strip_known_extension(path.name): path for path in files}
    missing = sources - set(names)
    if missing:
        raise SystemExit(
            f"{source}{len(missing)} families that merged_families lists as members are not in it: "
            f"{examples(missing)}"
        )
    # nf-core/proteinfamilies `iterative` publishes the families rebuilt after merging there too.
    kept = [
        path
        for name, path in names.items()
        if name in sources or merge_of(name, merges) is None
    ]
    rows = write_members("members_before.tsv", kept, registry)
    if not rows:
        raise SystemExit(f"{source}no records in {len(kept)} files")
    unmapped = rejected_rows(rows, "unmapped")
    ambiguous = rejected_rows(rows, "ambiguous")
    members = {row["universe_id"] for row in rows if row["universe_id"]}
    unmapped_fraction, ambiguous_fraction, _coverage = id_fractions(
        len(rows), members, unmapped, ambiguous, registry
    )
    gate_ids(args, unmapped_fraction, ambiguous_fraction, source)
    if input_ids is not None and members - input_ids:
        raise SystemExit(
            f"{source}{len(members - input_ids)} members are not in input_fasta: "
            f"{examples(members - input_ids)}"
        )


def prepare_clusters(args, registry, input_ids):
    """Write `starting_clusters.tsv`: the initial clusters large enough to start a family."""
    source = "initial_clustering: "
    resolutions = write_starting_clusters(
        "starting_clusters.tsv",
        args.initial_clustering,
        args.min_cluster_size,
        registry,
    )
    if not resolutions:
        raise SystemExit(f"{source}no clusters in the table")
    statuses = [resolution.status for resolution in resolutions.values()]
    gate_ids(
        args,
        statuses.count("unmapped") / len(statuses),
        statuses.count("ambiguous") / len(statuses),
        source,
    )
    members = {resolution.universe_id for resolution in resolutions.values()} - {None}
    if input_ids is not None and members - input_ids:
        raise SystemExit(
            f"{source}{len(members - input_ids)} members are not in input_fasta: "
            f"{examples(members - input_ids)}"
        )


def main():
    args = parse_args()
    verify_universe_checksum(args.pre_universe_fasta, args.pre_universe_sha256)

    output_dir = Path(args.output_dir)
    write_flat(Path(args.msas), output_dir)
    files = discover_alignment_files(output_dir)
    check_family_keys(files)
    source = Path(args.msas) if Path(args.msas).is_dir() else output_dir
    skipped = {path.name for path in source.iterdir()} - {path.name for path in files}
    if skipped:
        print(
            f"Warning: {len(skipped)} entries of msa_dir are not scored, their extension is not "
            f"one of {', '.join(KNOWN_ALIGNMENT_EXTENSIONS)}: {examples(skipped)}",
            file=sys.stderr,
        )

    registry = load_registry(args.id_registry, args.pre_universe_fasta)
    input_ids = (
        check_input_fasta(args.input_fasta, registry) if args.input_fasta else None
    )
    rows = write_members("members.tsv", files, registry)
    if not rows:
        raise SystemExit(
            f"No MSA records in msa_dir ({len(files)} files with a known extension: "
            f"{', '.join(KNOWN_ALIGNMENT_EXTENSIONS)})"
        )
    members = {row["universe_id"] for row in rows if row["universe_id"]}
    unmapped = rejected_rows(rows, "unmapped")
    ambiguous = rejected_rows(rows, "ambiguous")

    # Left in the task's work directory for a rejected row; scoring publishes its own.
    write_rejected("unmapped.tsv", unmapped)
    write_rejected("ambiguous.tsv", ambiguous)
    warn_and_gate(
        args, *id_fractions(len(rows), members, unmapped, ambiguous, registry)
    )

    if input_ids is not None and members - input_ids:
        raise SystemExit(
            f"{len(members - input_ids)} MSA members are not in input_fasta: "
            f"{examples(members - input_ids)}"
        )
    if args.families_before:
        prepare_before(args, registry, input_ids)
    if args.initial_clustering:
        prepare_clusters(args, registry, input_ids)
    write_originals(
        "originals.tsv", args.original_base_dir, args.metadata, registry, input_ids
    )


if __name__ == "__main__":
    main()
