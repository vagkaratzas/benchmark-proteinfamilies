process COMPARE_BENCHMARK_RUNS {
    tag "$meta.id"
    label 'process_single'

    conda "${moduleDir}/environment.yml"
    container "${ workflow.containerEngine == 'singularity' && !task.ext.singularity_pull_docker_container ?
        'https://community-cr-prod.seqera.io/docker/registry/v2/blobs/sha256/3a/3af05bd5854cf509731bce100d59783262ba89546a2d980ff74e2b85ef23e965/data' :
        'community.wave.seqera.io/library/matplotlib_pandas_python:894947e54c3969d1' }"

    input:
    val meta
    path scorecards            , stageAs: 'scorecards/scorecard_??.tsv'
    path family_metrics        , stageAs: 'family_metrics/family_metrics_??.tsv'
    path split_merge_summaries , stageAs: 'split_merge/split_merge_summary_??.tsv'
    path db_coverage_files     , stageAs: 'db_coverage/sequence_coverage_??.txt'
    path curated_sequences     , stageAs: 'curated_sequences/curated_sequences_??.tsv'
    path runtime_files         , stageAs: 'runtime/runtime_??.tsv'
    path decoy_stats           , stageAs: 'decoy_stats/decoy_stats_??.csv'
    path sampled_fasta
    path metadata
    path benchmark_ids
    path post_common

    output:
    tuple val(meta), path("benchmark_comparison.csv")        , emit: comparison
    tuple val(meta), path("paired_comparison.csv")           , emit: paired
    tuple val(meta), path("benchmark_comparison_mqc.csv")    , emit: mqc_csv
    tuple val(meta), path("paired_comparison_mqc.csv")       , emit: mqc_paired
    tuple val(meta), path("f1_jaccard_distribution_mqc.png") , emit: mqc_f1_plot
    tuple val(meta), path("db_layer_coverage_mqc.png")       , emit: mqc_db_plot

    tuple val("${task.process}"), val('python'), eval("python --version 2>&1 | sed 's/Python //g'"), emit: versions_python, topic: versions
    tuple val("${task.process}"), val('matplotlib'), eval("python -c \"import importlib.metadata; print(importlib.metadata.version('matplotlib'))\""), emit: versions_matplotlib, topic: versions
    tuple val("${task.process}"), val('pandas'), eval("python -c \"import importlib.metadata; print(importlib.metadata.version('pandas'))\""), emit: versions_pandas, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    """
    export PYTHONPATH="\$PWD:\${PYTHONPATH:-}"
    compare_benchmark_runs.py \\
        --scorecards scorecards/*.tsv \\
        --family_metrics family_metrics/*.tsv \\
        --split_merge_summaries split_merge/*.tsv \\
        --db_coverage_files db_coverage/*.txt \\
        --curated_sequences curated_sequences/*.tsv \\
        --runtime_files runtime/*.tsv \\
        --decoy_stats decoy_stats/*.csv \\
        --original_base_dir ${sampled_fasta} \\
        --metadata ${metadata} \\
        --output_csv benchmark_comparison.csv \\
        --paired_csv paired_comparison.csv \\
        --paired_mqc_csv paired_comparison_mqc.csv \\
        --mqc_csv benchmark_comparison_mqc.csv \\
        --f1_jaccard_plot f1_jaccard_distribution_mqc.png \\
        --db_coverage_plot db_layer_coverage_mqc.png
    """

    stub:
    """
    touch benchmark_comparison.csv paired_comparison.csv benchmark_comparison_mqc.csv paired_comparison_mqc.csv f1_jaccard_distribution_mqc.png db_layer_coverage_mqc.png
    """
}
