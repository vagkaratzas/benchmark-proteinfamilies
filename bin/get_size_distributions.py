#!/usr/bin/env python3
"""Compare the size distributions of the curated families a tool matched and those it missed.

Answers whether a tool's misses are systematic -- e.g. only ever missing the small families -- which
a single coverage number hides.
"""

import argparse
from pathlib import Path

import pandas as pd

from post_common import verify_universe_checksum


def parse_args():
    parser = argparse.ArgumentParser(
        description="Analyze matched and unmatched family size distributions based on similarity results."
    )
    parser.add_argument(
        "--metadata_file",
        required=True,
        help="Path to metadata TSV file (with protein_count, dbkey, etc.).",
    )
    parser.add_argument(
        "--similarity_files",
        nargs="+",
        required=True,
        help="Similarity results TSV of each run.",
    )
    parser.add_argument(
        "--output_dir", required=True, help="Folder to write one folder per run into."
    )
    parser.add_argument("--pre_universe_fasta", required=True)
    parser.add_argument("--pre_universe_sha256", required=True)
    parser.add_argument("--samples", nargs="+", required=True)
    parser.add_argument("--tools", nargs="+", required=True)
    return parser.parse_args()


def main():
    args = parse_args()
    universe_sha256 = verify_universe_checksum(
        args.pre_universe_fasta, args.pre_universe_sha256
    )

    metadata_df = pd.read_csv(args.metadata_file)
    for sample, tool, similarity_file in zip(
        args.samples, args.tools, args.similarity_files, strict=True
    ):
        output_dir = Path(args.output_dir) / sample
        output_dir.mkdir(parents=True)
        write_run(
            metadata_df, similarity_file, output_dir, sample, tool, universe_sha256
        )


def write_run(metadata_df, similarity_file, output_dir, sample, tool, universe_sha256):
    similarity_df = pd.read_csv(similarity_file, sep="\t")
    size_col = (
        "protein_count" if "protein_count" in metadata_df.columns else "num_members"
    )

    # Get unique matched IDs
    matched_ids = set(similarity_df["original_basename"].unique())

    # Split metadata into matched and unmatched
    matched_df = metadata_df[metadata_df["dbkey"].isin(matched_ids)].copy()
    unmatched_df = metadata_df[~metadata_df["dbkey"].isin(matched_ids)].copy()

    # Open output file
    with (output_dir / "size_distributions.txt").open("w") as out_f:
        out_f.write(f"sample\t{sample}\n")
        out_f.write(f"tool\t{tool}\n")
        out_f.write(f"universe_sha256\t{universe_sha256}\n\n")
        # Original distribution
        out_f.write(f"Original size distribution ({size_col} column):\n")
        out_f.write(str(metadata_df[size_col].describe()) + "\n\n")

        # Matched distribution
        out_f.write(f"Matched size distribution ({size_col} column):\n")
        out_f.write(str(matched_df[size_col].describe()) + "\n\n")

        # Unmatched distribution
        out_f.write(f"Unmatched size distribution ({size_col} column):\n")
        out_f.write(str(unmatched_df[size_col].describe()) + "\n\n")

    # Optionally save splits too if you want
    for frame in (matched_df, unmatched_df):
        frame.insert(0, "universe_sha256", universe_sha256)
        frame.insert(0, "tool", tool)
        frame.insert(0, "sample", sample)
    matched_df.to_csv(output_dir / "matched_metadata.tsv", sep="\t", index=False)
    unmatched_df.to_csv(output_dir / "unmatched_metadata.tsv", sep="\t", index=False)


if __name__ == "__main__":
    main()
