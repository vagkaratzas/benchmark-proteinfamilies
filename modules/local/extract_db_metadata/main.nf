process EXTRACT_DB_METADATA {
    tag "$meta.id"
    label 'process_single'

    conda "${moduleDir}/environment.yml"
    container "${ workflow.containerEngine == 'singularity' && !task.ext.singularity_pull_docker_container ?
        'https://community-cr-prod.seqera.io/docker/registry/v2/blobs/sha256/31/313e1c18a344323886cf97a151ab66d81c1a146fb129558cb9382b69a72d5532/data' :
        'community.wave.seqera.io/library/python:b1b4b1f458c605bb' }"

    input:
    tuple val(meta), path(alignments)

    output:
    tuple val(meta), path("*_metadata.tsv"), emit: metadata

    tuple val("${task.process}"), val('python'), eval("python --version 2>&1 | sed 's/Python //g'"), emit: versions_python, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    def dbType = meta.db_type ?: meta.id
    """
    extract_db_metadata.py \\
        --db_type ${dbType} \\
        ${alignments} ${dbType}_metadata.tsv
    """

    stub:
    def dbType = meta.db_type ?: meta.id
    """
    touch ${dbType}_metadata.tsv
    """
}
