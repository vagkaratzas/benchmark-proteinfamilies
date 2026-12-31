#!/usr/bin/env python3
"""Compare scorecards and metric distributions across POST samplesheet rows.

The ranking is EXPLORATORY. Rank 1 is the highest composite_exploratory value;
sorting is descending by composite_exploratory, then ascending by sample/tool to
make ties deterministic.

The paired comparison takes the best F1 of every curated family in both runs, 0 for a family a run
missed, so the families' own difficulty cancels out of the difference. F1 can rise while sequences drop
out of every family, so the curated sequences that both runs or only one of them found stand beside it.
"""

import argparse
import csv
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from post_common import family_files_from_metadata

BOOTSTRAP_DRAWS = 5000
BOOTSTRAP_SEED = 1
SAME_F1_MARGIN = 0.01
MAX_MQC_PAIRS = 100
PAIRED_FIELDS = [
    "run_a",
    "run_b",
    "db_layer",
    "n_families",
    "mean_best_f1_a",
    "mean_best_f1_b",
    "mean_difference",
    "ci95_low",
    "ci95_high",
    "n_a_better",
    "n_a_worse",
    "n_within_margin",
    "sequence_coverage_a",
    "sequence_coverage_b",
    "sequence_coverage_difference",
    "n_sequences_both",
    "n_sequences_only_a",
    "n_sequences_only_b",
    "n_families_a_loses_half",
    "n_families_b_loses_half",
]


def parse_args():
    parser = argparse.ArgumentParser(
        description="Collect per-run scorecards and plots across benchmark rows."
    )
    parser.add_argument("--scorecards", nargs="+", required=True)
    parser.add_argument("--family_metrics", nargs="+", required=True)
    parser.add_argument("--split_merge_summaries", nargs="+", required=True)
    parser.add_argument("--db_coverage_files", nargs="*", default=[])
    parser.add_argument("--curated_sequences", nargs="+", required=True)
    parser.add_argument("--runtime_files", nargs="*", default=[])
    parser.add_argument("--decoy_stats", nargs="+", required=True)
    parser.add_argument("--original_base_dir", required=True)
    parser.add_argument("--metadata", required=True)
    parser.add_argument("--output_csv", required=True)
    parser.add_argument("--paired_csv", default="paired_comparison.csv")
    parser.add_argument("--paired_mqc_csv", default="paired_comparison_mqc.csv")
    parser.add_argument("--mqc_csv", default="benchmark_comparison_mqc.csv")
    parser.add_argument(
        "--f1_jaccard_plot",
        default="f1_jaccard_distribution_mqc.png",
    )
    parser.add_argument(
        "--db_coverage_plot",
        default="db_layer_coverage_mqc.png",
    )
    return parser.parse_args()


def read_table(path, delimiter="\t"):
    with Path(path).open(newline="") as handle:
        return list(
            csv.DictReader(
                (line for line in handle if not line.startswith("#")),
                delimiter=delimiter,
            )
        )


def rows_from_files(paths, delimiter="\t"):
    rows = []
    for path in paths:
        rows.extend(read_table(path, delimiter=delimiter))
    return rows


def decoy_contamination(decoy_rows):
    """Per run: decoy rows in families with curated sequences, those families, decoy-only ones."""
    totals = {}
    for row in decoy_rows:
        total = totals.setdefault(
            row["sample"],
            {
                "sample": row["sample"],
                "contaminating_decoy_rows": 0,
                "n_contaminated_families": 0,
                "n_decoy_only_families": 0,
            },
        )
        contaminating = int(row["contaminating_decoy_count"])
        total["contaminating_decoy_rows"] += contaminating
        total["n_contaminated_families"] += contaminating > 0
        total["n_decoy_only_families"] += int(row["decoy_count"]) > contaminating
    return list(totals.values())


def found_sequences(samples, curated_rows):
    """{layer: (universe ids, runs x ids)} and {(layer, family): runs x members}, 1 for a found one."""
    run = {sample: index for index, sample in enumerate(samples)}
    ids, families, found = {}, {}, {}
    for row in curated_rows:
        layer, family, uid = row["db_layer"], row["family"], row["universe_id"]
        for key in ("all", layer):
            # A sequence of two curated families counts once per layer.
            ids.setdefault(key, {}).setdefault(uid, None)
        families.setdefault((layer, family), {}).setdefault(uid, None)
        if row["found"] == "1":
            found.setdefault(uid, set()).add(run[row["sample"]])

    def matrix(uids):
        # Float: the products below then use the fast matrix routines, and stay exact.
        cells = np.zeros((len(samples), len(uids)))
        for column, uid in enumerate(uids):
            cells[list(found.get(uid, ())), column] = 1
        return cells

    return (
        {layer: matrix(uids) for layer, uids in ids.items()},
        {family: matrix(uids) for family, uids in families.items()},
    )


def shared_sequences(samples, curated_rows, layers):
    """Per layer: curated sequences each two runs both found, their total, and the families where the
    first run of a pair holds under half of what the second found."""
    by_layer, by_family = found_sequences(samples, curated_rows)
    shared = {}
    for layer in layers:
        cells = by_layer.get(layer, np.zeros((len(samples), 0)))
        loses_half = np.zeros((len(samples), len(samples)), dtype=int)
        for (family_layer, _family), members in by_family.items():
            if layer in ("all", family_layer):
                both = members @ members.T
                loses_half += both < np.diag(both) / 2
        shared[layer] = cells @ cells.T, cells.shape[1], loses_half
    return shared


def paired_rows(samples, metric_rows, families, curated_rows):
    """Compare every two runs over the same curated families, `samples` in rank order."""
    column = {key: index for index, key in enumerate(families)}
    run = {sample: index for index, sample in enumerate(samples)}
    best = np.zeros((len(samples), len(families)))
    for row in metric_rows:
        cell = run[row["sample"]], column[row["db_layer"], row["original_family"]]
        best[cell] = max(best[cell], float(row["f1"]))

    layers = np.array([db_layer for db_layer, _family in families])
    rows = []
    layer_names = ["all", *sorted(set(layers))]
    shared = shared_sequences(samples, curated_rows, layer_names)
    for layer in layer_names:
        found, n_sequences, loses_half = shared[layer]
        coverage = np.diag(found) / max(n_sequences, 1)
        f1 = best if layer == "all" else best[:, layers == layer]
        n_families = f1.shape[1]
        # One set of draws for all pairs: how often each family is drawn, per draw.
        rng = np.random.default_rng(BOOTSTRAP_SEED)
        draws = rng.integers(0, n_families, (BOOTSTRAP_DRAWS, n_families))
        weights = np.array([np.bincount(d, minlength=n_families) for d in draws])
        means = f1 @ weights.T / n_families
        for a in range(len(samples) - 1):
            lows, highs = np.percentile(means[a] - means[a + 1 :], [2.5, 97.5], axis=1)
            for b, low, high in zip(range(a + 1, len(samples)), lows, highs):
                # The F1 table holds six decimals, so anything finer is float noise.
                difference = np.round(f1[a] - f1[b], 6)
                better = int((difference > SAME_F1_MARGIN).sum())
                worse = int((difference < -SAME_F1_MARGIN).sum())
                rows.append(
                    {
                        "run_a": samples[a],
                        "run_b": samples[b],
                        "db_layer": layer,
                        "n_families": n_families,
                        "mean_best_f1_a": f"{f1[a].mean():.6f}",
                        "mean_best_f1_b": f"{f1[b].mean():.6f}",
                        "mean_difference": f"{difference.mean():.6f}",
                        "ci95_low": f"{low:.6f}",
                        "ci95_high": f"{high:.6f}",
                        "n_a_better": better,
                        "n_a_worse": worse,
                        "n_within_margin": n_families - better - worse,
                        "sequence_coverage_a": f"{coverage[a]:.6f}",
                        "sequence_coverage_b": f"{coverage[b]:.6f}",
                        "sequence_coverage_difference": f"{coverage[a] - coverage[b]:.6f}",
                        "n_sequences_both": int(found[a, b]),
                        "n_sequences_only_a": int(found[a, a] - found[a, b]),
                        "n_sequences_only_b": int(found[b, b] - found[a, b]),
                        "n_families_a_loses_half": int(loses_half[a, b]),
                        "n_families_b_loses_half": int(loses_half[b, a]),
                    }
                )
    return rows


def write_paired(path, rows):
    with Path(path).open("w", newline="") as handle:
        handle.write(
            "# best F1 per curated family, a missed family = 0; difference = run_a - run_b; "
            f"95% interval of {BOOTSTRAP_DRAWS} bootstrap draws of the families, "
            f"seed {BOOTSTRAP_SEED}; margin {SAME_F1_MARGIN}\n"
        )
        handle.write(
            "# sequences: curated universe_ids in any family of the run; a_loses_half = families where run_a "
            "holds fewer than half of the sequences run_b found\n"
        )
        writer = csv.DictWriter(handle, fieldnames=PAIRED_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def write_paired_mqc(path, rows):
    """MultiQC keys a table row by its first column, so the two runs share one; `all` rows only."""
    rows = [row for row in rows if row["db_layer"] == "all"]
    if len(rows) > MAX_MQC_PAIRS:
        rows = [row for row in rows if row["run_a"] == rows[0]["run_a"]]
    fields = PAIRED_FIELDS[PAIRED_FIELDS.index("n_families") :]
    with Path(path).open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["comparison", *fields])
        for row in rows:
            name = f"{row['run_a']} vs {row['run_b']}"
            writer.writerow([name, *(row[field] for field in fields)])


def comparison_frame(scorecards, split_summaries, runtimes=(), decoys=()):
    score_df = pd.DataFrame(scorecards)
    split_df = pd.DataFrame(split_summaries)
    if score_df.empty:
        return pd.DataFrame()

    for column in [
        "composite_exploratory",
        "mean_f1",
        "family_coverage",
        "sequence_coverage",
        "no_decoy_recruitment",
        "decoy_recruitment_rate",
        "no_split_merge",
        "split_merge_rate",
        "parent_id_coverage_aux",
    ]:
        if column in score_df:
            score_df[column] = pd.to_numeric(score_df[column])

    if not split_df.empty:
        keep = [
            "sample",
            "tool",
            "n_splits",
            "n_merges",
            "n_one_to_one",
            "n_vanished",
            "n_spurious",
            "n_cross_db_matches",
            "n_merges_excl_overlapping_originals",
            "n_high_overlap_generated_pairs",
            "multi_family_fraction",
        ]
        split_df = split_df[[column for column in keep if column in split_df]]
        merged = score_df.merge(split_df, on=["sample", "tool"], how="left")
    else:
        merged = score_df

    # Left join by sample: a run without a trace keeps its row, with empty runtime cells.
    runtime_df = pd.DataFrame(runtimes)
    if not runtime_df.empty:
        runtime_df = runtime_df.drop(columns=["tool"]).drop_duplicates("sample")
        merged = merged.merge(runtime_df, on="sample", how="left")

    if decoys:
        merged = merged.merge(pd.DataFrame(decoys), on="sample", how="left")

    merged = merged.sort_values(
        ["composite_exploratory", "sample", "tool"],
        ascending=[False, True, True],
    ).reset_index(drop=True)
    merged.insert(0, "rank_exploratory_desc", range(1, len(merged) + 1))
    return merged


def write_comparison(path, frame):
    with Path(path).open("w", newline="") as handle:
        handle.write(
            "# EXPLORATORY ranking: rank 1 is highest composite_exploratory; "
            "sort=descending composite_exploratory\n"
        )
        frame.to_csv(handle, index=False)


def write_mqc_csv(path, frame):
    frame.to_csv(path, index=False)


def blank_plot(path, message):
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.text(0.5, 0.5, message, ha="center", va="center")
    ax.set_axis_off()
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_width(n_runs, per_run):
    # Matplotlib refuses an image over 65,536 pixels wide.
    return min(max(8, n_runs * per_run), 100)


def plot_f1_jaccard(rows, output_path, samples):
    frame = pd.DataFrame(rows)
    if frame.empty:
        blank_plot(output_path, "No family metric rows")
        return

    frame["f1"] = pd.to_numeric(frame["f1"])
    frame["jaccard"] = pd.to_numeric(frame["jaccard"])
    # Per run, not per tool: a sweep holds many runs of one tool.
    by_sample = dict(tuple(frame.groupby("sample")))
    fig, axes = plt.subplots(1, 2, figsize=(plot_width(len(samples), 1.8), 5))
    for ax, metric, title in [
        (axes[0], "f1", "F1 distribution"),
        (axes[1], "jaccard", "Jaccard distribution"),
    ]:
        data = [
            by_sample[sample][metric].tolist() if sample in by_sample else []
            for sample in samples
        ]
        ax.boxplot(data, showfliers=False)
        ax.set_xticklabels(samples)
        ax.set_title(title)
        ax.set_ylabel(metric)
        ax.set_ylim(0, 1.05)
        ax.tick_params(axis="x", rotation=90)
    fig.tight_layout()
    fig.savefig(output_path, dpi=150)
    plt.close(fig)


def plot_db_coverage(rows, output_path, samples):
    frame = pd.DataFrame(rows)
    if frame.empty:
        blank_plot(output_path, "No db-layer coverage rows")
        return

    frame["matched"] = pd.to_numeric(frame["matched"])
    grouped = (
        frame.pivot(index="sample", columns="db", values="matched")
        .reindex(samples)
        .fillna(0)
    )
    ax = grouped.plot(
        kind="bar", stacked=True, figsize=(plot_width(len(samples), 1.6), 5)
    )
    ax.set_xlabel("run")
    ax.set_ylabel("matched universe_id count")
    ax.set_title("DB-layer sequence coverage")
    ax.legend(title="db_layer", bbox_to_anchor=(1.02, 1), loc="upper left")
    ax.figure.tight_layout()
    ax.figure.savefig(output_path, dpi=150)
    plt.close(ax.figure)


def main():
    args = parse_args()
    scorecards = rows_from_files(args.scorecards)
    family_metrics = rows_from_files(args.family_metrics)
    split_summaries = rows_from_files(args.split_merge_summaries)
    db_coverage = rows_from_files(args.db_coverage_files)
    # One file at a time: a wide sweep has millions of these rows.
    curated = (row for path in args.curated_sequences for row in read_table(path))
    runtimes = rows_from_files(args.runtime_files)

    decoys = decoy_contamination(rows_from_files(args.decoy_stats, delimiter=","))
    families = [
        (db_layer, family)
        for db_layer, family, _path, _row in family_files_from_metadata(
            args.original_base_dir, args.metadata
        )
    ]

    comparison = comparison_frame(scorecards, split_summaries, runtimes, decoys)
    samples = comparison["sample"].tolist()
    paired = paired_rows(samples, family_metrics, families, curated)
    write_paired(args.paired_csv, paired)
    write_paired_mqc(args.paired_mqc_csv, paired)
    write_comparison(args.output_csv, comparison)
    write_mqc_csv(args.mqc_csv, comparison)
    plot_f1_jaccard(family_metrics, args.f1_jaccard_plot, samples)
    plot_db_coverage(db_coverage, args.db_coverage_plot, samples)


if __name__ == "__main__":
    main()
