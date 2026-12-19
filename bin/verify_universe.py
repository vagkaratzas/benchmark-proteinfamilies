#!/usr/bin/env python3
"""Check once, before any run is scored, that the PRE files POST was given belong together.

The registry must describe the checksum-verified universe FASTA, and a version 2 registry must
carry the digest of the sampled references. Opaque ids repeat across PRE runs (`bm0000001` is in
every universe), so files of two runs would otherwise mix without an unresolved id.

Prints one line for a legacy registry, whose references cannot be checked; nothing otherwise.
"""

import argparse
import re
from pathlib import Path

from benchmark_ids import load_registry
from post_common import examples, read_sequence_hashes, verify_universe_checksum
from prepare_benchmark_fasta import references_digest


UNIVERSE_ID_PATTERN = re.compile(r"bm[0-9]{7}")


def parse_args():
    parser = argparse.ArgumentParser(
        description="Check that the PRE registry, universe and sampled references match."
    )
    parser.add_argument("--id_registry", required=True)
    parser.add_argument("--pre_universe_fasta", required=True)
    parser.add_argument("--pre_universe_sha256", required=True)
    parser.add_argument("--metadata", required=True)
    parser.add_argument("--sampled_fasta_dir", required=True)
    return parser.parse_args()


def check_sequences(registry, universe_fasta):
    recorded = {uid: row["seq_sha1"] for uid, row in registry.rows.items()}
    observed = read_sequence_hashes(universe_fasta)
    # Symmetric difference of (id, hash) pairs: ids on one side only, and changed sequences.
    different = {uid for uid, _sha1 in recorded.items() ^ observed.items()}
    if different:
        raise SystemExit(
            f"id_registry.tsv does not describe the universe FASTA: {len(different)} ids are "
            f"missing from one of them or differ in sequence: {examples(different)}"
        )


def check_references(registry, metadata, sampled_fasta_dir):
    not_opaque = {
        uid for uid in registry.rows if not UNIVERSE_ID_PATTERN.fullmatch(uid)
    }
    if not_opaque:
        raise SystemExit(
            f"A version 2 registry must hold only opaque ids: {examples(not_opaque)}"
        )
    recorded = registry.header.get("references_sha256")
    if not recorded:
        raise SystemExit(
            "A version 2 registry must carry '# references_sha256=': use the id_registry.tsv "
            "PRE wrote beside combined_decoy.faa"
        )
    observed = references_digest(metadata, sampled_fasta_dir)
    if observed != recorded:
        raise SystemExit(
            "The sampled metadata and FASTAs are not those of this registry: their digest is "
            f"{observed}, but the registry records {recorded}"
        )


def main():
    args = parse_args()
    verify_universe_checksum(args.pre_universe_fasta, args.pre_universe_sha256)
    registry = load_registry(args.id_registry)
    check_sequences(registry, args.pre_universe_fasta)
    if "registry_version" not in registry.header:
        print(
            "Legacy id_registry.tsv (no registry_version): the sampled metadata and FASTAs "
            "cannot be checked against it"
        )
        return
    check_references(registry, Path(args.metadata), Path(args.sampled_fasta_dir))


if __name__ == "__main__":
    main()
