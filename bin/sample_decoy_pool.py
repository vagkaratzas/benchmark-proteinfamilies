#!/usr/bin/env python3
"""Draw the SwissProt proteins that compete to become decoys, in random order.

Searching a random pool instead of all of SwissProt is what makes the strict decoy searches
affordable. SwissProt names carry the protein (`CYB_HUMAN`, `CYB_MOUSE`), so the pool takes one
entry per protein name: orthologs could not both become decoys anyway.
"""

import argparse
import gzip
import random
import re

ENTRY_NAME = re.compile(r"^(?:sp|tr)\|[^|]+\|([^|_]+)_[^|_]+$")


def parse_args():
    parser = argparse.ArgumentParser(
        description="Draw a random pool of decoy candidates."
    )
    parser.add_argument("--fasta_file", required=True, help="SwissProt FASTA")
    parser.add_argument(
        "--families_fasta", required=True, help="Sampled family sequences"
    )
    parser.add_argument("--pool_size", type=int, required=True)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument(
        "--output_pool", required=True, help="Pool FASTA, in random order"
    )
    parser.add_argument(
        "--output_search_db",
        required=True,
        help="Families plus pool, the DIAMOND database",
    )
    return parser.parse_args()


def read_fasta(path):
    name, chunks = None, []
    with (gzip.open if path.endswith(".gz") else open)(path, "rt") as handle:
        for line in handle:
            if line.startswith(">"):
                if name is not None:
                    yield name, "".join(chunks)
                name, chunks = line[1:].split(None, 1)[0], []
            else:
                chunks.append(line.strip())
    if name is not None:
        yield name, "".join(chunks)


def protein_name(entry):
    match = ENTRY_NAME.match(entry)
    return match.group(1) if match else entry


def draw_pool(records, size, rng):
    records = list(records)
    rng.shuffle(records)
    names, sequences, pool = set(), set(), []
    for entry, seq in records:
        if len(pool) == size:
            break
        name = protein_name(entry)
        if name in names or seq in sequences:
            continue
        names.add(name)
        sequences.add(seq)
        pool.append((entry, seq))
    return pool


def main():
    args = parse_args()
    pool = draw_pool(
        read_fasta(args.fasta_file), args.pool_size, random.Random(args.seed)
    )
    text = "".join(f">{entry}\n{seq}\n" for entry, seq in pool)
    with open(args.output_pool, "w") as out:
        out.write(text)
    with open(args.output_search_db, "w") as out, open(args.families_fasta) as families:
        for line in families:
            out.write(line)
        out.write(text)
    print(f"[DONE] Drew {len(pool)} decoy candidates")


if __name__ == "__main__":
    main()
