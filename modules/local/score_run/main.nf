process SCORE_RUN {
    tag "$meta.id"
    label 'process_single'

    conda "${moduleDir}/environment.yml"
    container "${ workflow.containerEngine == 'singularity' && !task.ext.singularity_pull_docker_container ?
        'https://community-cr-prod.seqera.io/docker/registry/v2/blobs/sha256/eb/eb3700531c7ec639f59f084ab64c05e881d654dcf829db163539f2f0b095e09d/data' :
        'community.wave.seqera.io/library/biopython:1.84--3318633dad0031e7' }"

    input:
    // One of msa_dir and msa_archive is set, the other is []; the other files are optional. The fixed names
    // keep a user's file name out of the script. dir_states is there for the task hash only.
    tuple val(meta), path(msa_dir, stageAs: 'msas_in'), path(msa_archive, stageAs: 'msas.tar.gz'), path(clustering_tsv, stageAs: 'clustering.tsv'), path(input_fasta, stageAs: 'input.fasta'), path(trace, stageAs: 'trace.txt'), path(families_before, stageAs: 'families_before_in'), path(merged_families, stageAs: 'merged_families.tsv'), path(initial_clustering, stageAs: 'initial_clustering.tsv'), val(min_cluster_size), val(dir_states)
    path sampled_fasta
    path metadata
    path id_registry
    path pre_universe_fasta
    path pre_universe_sha256
    // Every script that score_run.py imports, so that an edit to one changes the task hash.
    path scoring_scripts
    val match_threshold
    val association_threshold
    val max_unmapped_fraction
    val max_ambiguous_fraction
    val min_intersection_size
    val min_universe_coverage
    val scorecard_weights

    output:
    tuple val(meta), path("reproducibility_stats/jaccard_similarities.csv"), emit: edgelist
    tuple val(meta), path("reproducibility_stats/decoy_stats.csv")         , emit: decoys
    tuple val(meta), path("family_metrics/family_metrics.tsv")             , emit: metrics
    tuple val(meta), path("split_merge/split_merge_summary.tsv")           , emit: summary
    tuple val(meta), path("scorecard/scorecard.tsv")                       , emit: scorecard
    tuple val(meta), path("db_coverage/sequence_coverage.txt")             , emit: coverage
    tuple val(meta), path("db_coverage/curated_sequences.tsv")             , emit: curated
    tuple val(meta), path("runtime/runtime.tsv")                           , emit: runtime
    tuple val(meta), path("{split_merge,scorecard}/*_mqc.csv")             , emit: mqc
    // Everything a run publishes, in its folders.
    tuple val(meta), path("{db_coverage,family_metrics,investigation,merging,missed_families,reproducibility_stats,runtime,scorecard,sequence_coverage,split_merge}/*"), emit: tables
    // Nextflow shows no stderr of a task that passed, so the caller logs the warnings in it.
    tuple val(meta), path(".command.err")                                  , emit: stderr

    tuple val("${task.process}"), val('python'), eval("python --version 2>&1 | sed 's/Python //g'"), emit: versions_python, topic: versions
    tuple val("${task.process}"), val('biopython'), eval("python -c 'import Bio; print(Bio.__version__)'"), emit: versions_biopython, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    def msas = msa_dir ? 'msas_in' : 'msas.tar.gz'
    def optional = [
        clustering_tsv ? '--clustering_tsv clustering.tsv' : '',
        input_fasta ? '--input_fasta input.fasta' : '',
        trace ? '--trace trace.txt' : '',
        families_before ? '--families_before families_before_in' : '',
        merged_families ? '--merged_families merged_families.tsv' : '',
        initial_clustering ? "--initial_clustering initial_clustering.tsv --min_cluster_size ${min_cluster_size}" : '',
        min_universe_coverage ? "--min_universe_coverage ${min_universe_coverage}" : '',
        scorecard_weights ? "--scorecard_weights '${scorecard_weights}'" : ''
    ].findAll().join(' ')
    """
    export PYTHONPATH="\$PWD:\${PYTHONPATH:-}"
    score_run.py \\
        --msas ${msas} \\
        --sample '${meta.id}' \\
        --tool '${meta.tool}' \\
        --original_base_dir ${sampled_fasta} \\
        --metadata ${metadata} \\
        --id_registry ${id_registry} \\
        --pre_universe_fasta ${pre_universe_fasta} \\
        --pre_universe_sha256 ${pre_universe_sha256} \\
        --match_threshold ${match_threshold} \\
        --association_threshold ${association_threshold} \\
        --min_intersection_size ${min_intersection_size} \\
        --max_unmapped_fraction ${max_unmapped_fraction} \\
        --max_ambiguous_fraction ${max_ambiguous_fraction} \\
        ${optional}
    """

    stub:
    """
    mkdir db_coverage family_metrics missed_families reproducibility_stats runtime scorecard sequence_coverage split_merge
    touch db_coverage/{curated_sequences.tsv,family_coverage.csv,sequence_coverage.txt}
    touch family_metrics/{family_metrics.tsv,family_metrics_mqc.csv}
    touch missed_families/{missed_families.tsv,missed_families_summary.tsv}
    touch reproducibility_stats/{ambiguous.tsv,decoy_stats.csv,jaccard_qc.tsv,jaccard_similarities.csv,unmapped.tsv}
    touch runtime/runtime.tsv
    touch scorecard/{scorecard.tsv,scorecard_mqc.csv}
    touch sequence_coverage/sequence_{decoy_counts,original_counts,summary,unknown_sequences}.txt
    touch split_merge/{original_overlap_baseline.tsv,split_merge_summary.tsv,split_merge_summary_mqc.csv}
    """
}
