process VERIFY_UNIVERSE {
    tag "universe"
    label 'process_single'
    // An edit inside sampled_fasta/ leaves the task hash unchanged, so -resume would skip the check.
    cache false

    conda "${moduleDir}/environment.yml"
    container "${ workflow.containerEngine == 'singularity' && !task.ext.singularity_pull_docker_container ?
        'https://community-cr-prod.seqera.io/docker/registry/v2/blobs/sha256/eb/eb3700531c7ec639f59f084ab64c05e881d654dcf829db163539f2f0b095e09d/data' :
        'community.wave.seqera.io/library/biopython:1.84--3318633dad0031e7' }"

    input:
    path id_registry
    path pre_universe_fasta
    path pre_universe_sha256
    path metadata
    path sampled_fasta
    path benchmark_ids
    path post_common
    path prepare_benchmark_fasta

    output:
    // Empty unless the references could not be checked (legacy registry).
    stdout emit: note

    tuple val("${task.process}"), val('python'), eval("python --version 2>&1 | sed 's/Python //g'"), emit: versions_python, topic: versions
    tuple val("${task.process}"), val('biopython'), eval("python -c \"import importlib.metadata; print(importlib.metadata.version('biopython'))\""), emit: versions_biopython, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    """
    export PYTHONPATH="\$PWD:\${PYTHONPATH:-}"
    verify_universe.py \\
        --id_registry ${id_registry} \\
        --pre_universe_fasta ${pre_universe_fasta} \\
        --pre_universe_sha256 ${pre_universe_sha256} \\
        --metadata ${metadata} \\
        --sampled_fasta_dir ${sampled_fasta}
    """

    stub:
    """
    true
    """
}
