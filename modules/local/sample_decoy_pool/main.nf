process SAMPLE_DECOY_POOL {
    tag "$meta.id"
    label 'process_single'

    conda "${moduleDir}/environment.yml"
    container "${ workflow.containerEngine == 'singularity' && !task.ext.singularity_pull_docker_container ?
        'https://community-cr-prod.seqera.io/docker/registry/v2/blobs/sha256/31/313e1c18a344323886cf97a151ab66d81c1a146fb129558cb9382b69a72d5532/data' :
        'community.wave.seqera.io/library/python:b1b4b1f458c605bb' }"

    input:
    tuple val(meta), path(sp_fasta)
    path families_fasta
    val pool_size
    val seed

    output:
    tuple val(meta), path("decoy_pool.fasta")     , emit: pool
    tuple val(meta), path("decoy_search_db.fasta"), emit: search_db

    tuple val("${task.process}"), val('python'), eval("python --version 2>&1 | sed 's/Python //g'"), emit: versions_python, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    def seed_arg = seed == null ? '' : "--seed ${seed}"
    """
    sample_decoy_pool.py \\
        --fasta_file ${sp_fasta} \\
        --families_fasta ${families_fasta} \\
        --pool_size ${pool_size} \\
        --output_pool decoy_pool.fasta \\
        --output_search_db decoy_search_db.fasta \\
        ${seed_arg}
    """

    stub:
    """
    touch decoy_pool.fasta decoy_search_db.fasta
    """
}
