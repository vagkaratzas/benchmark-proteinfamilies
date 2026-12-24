process IDENTIFY_UNIPROT_DECOYS {
    tag "$meta.id"
    label 'process_single'

    conda "${moduleDir}/environment.yml"
    container "${ workflow.containerEngine == 'singularity' && !task.ext.singularity_pull_docker_container ?
        'https://community-cr-prod.seqera.io/docker/registry/v2/blobs/sha256/31/313e1c18a344323886cf97a151ab66d81c1a146fb129558cb9382b69a72d5532/data' :
        'community.wave.seqera.io/library/python:b1b4b1f458c605bb' }"

    input:
    tuple val(meta) , path(pool)
    tuple val(meta2), path(diamond_hits)
    tuple val(meta3), path(profile_hits)
    val num_decoys

    output:
    path "decoys.fasta", emit: decoys
    path "decoy_selection.tsv", emit: log

    tuple val("${task.process}"), val('python'), eval("python --version 2>&1 | sed 's/Python //g'"), emit: versions_python, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    """
    identify_uniprot_decoys.py \\
        --pool ${pool} \\
        --diamond_hits ${diamond_hits} \\
        --profile_hits ${profile_hits} \\
        --num_decoys ${num_decoys} \\
        --output_file decoys.fasta \\
        --log_file decoy_selection.tsv
    """

    stub:
    """
    touch decoys.fasta decoy_selection.tsv
    """
}
