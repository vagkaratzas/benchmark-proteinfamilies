#!/usr/bin/env python3
"""Select decoys: pool proteins related neither to a sampled family nor to each other.

A decoy related to a family is a curated sequence in disguise, so a tool is penalised for correctly
recruiting it. Decoys related to each other form real families of their own, so a tool is penalised
for finding those. Candidates are taken in pool order, which is already random.
"""

import argparse
from collections import defaultdict


def parse_args():
    parser = argparse.ArgumentParser(description="Select mutually unrelated decoys.")
    parser.add_argument(
        "--pool", required=True, help="Decoy candidates, in random order"
    )
    parser.add_argument(
        "--diamond_hits", required=True, help="Pool against families plus pool, tabular"
    )
    parser.add_argument(
        "--profile_hits",
        required=True,
        help="hmmsearch --tblout of family profiles on the pool",
    )
    parser.add_argument("--num_decoys", type=int, required=True)
    parser.add_argument("--output_file", required=True)
    parser.add_argument("--log_file", required=True)
    return parser.parse_args()


def read_fasta(path):
    records, name = {}, None
    with open(path) as handle:
        for line in handle:
            if line.startswith(">"):
                name = line[1:].split(None, 1)[0]
                records[name] = ""
            else:
                records[name] += line.strip()
    return records


def read_diamond(path, pool):
    """Pool proteins that hit a family, and the pool proteins each one is related to."""
    family_hits, related = set(), defaultdict(set)
    with open(path) as handle:
        for line in handle:
            query, subject = line.split("\t", 2)[:2]
            if subject not in pool:
                family_hits.add(query)
            elif query != subject:
                related[query].add(subject)
                related[subject].add(query)
    return family_hits, related


def read_profile_hits(path):
    with open(path) as handle:
        return {line.split(None, 1)[0] for line in handle if not line.startswith("#")}


def select(pool, excluded, related):
    chosen, blocked = [], set(excluded)
    for name in pool:
        if name not in blocked:
            chosen.append(name)
            blocked.update(related.get(name, ()))
    return chosen


def main():
    args = parse_args()
    pool = read_fasta(args.pool)
    by_sequence, related = read_diamond(args.diamond_hits, pool)
    by_profile = read_profile_hits(args.profile_hits)
    eligible = select(pool, by_sequence | by_profile, related)
    if len(eligible) < args.num_decoys:
        raise SystemExit(
            f"Only {len(eligible)} of the {args.num_decoys} decoys asked for: the pool of "
            f"{len(pool)} SwissProt proteins holds no more that are unrelated to the sampled "
            "families and to each other. Lower --num_decoys, or raise --decoy_pool_factor: the pool "
            "takes one entry per SwissProt protein name, so it stops growing near 97,000."
        )

    with open(args.output_file, "w") as out:
        for name in eligible[: args.num_decoys]:
            out.write(f">{name}\n{pool[name]}\n")
    with open(args.log_file, "w") as log:
        log.write(f"pool\t{len(pool)}\n")
        log.write(f"related_to_a_family_by_sequence\t{len(by_sequence)}\n")
        log.write(
            f"related_to_a_family_by_profile_only\t{len(by_profile - by_sequence)}\n"
        )
        log.write(f"unrelated_to_families_and_each_other\t{len(eligible)}\n")
        log.write(f"decoys\t{args.num_decoys}\n")


if __name__ == "__main__":
    main()
