process PREPARE_RUN {
    tag "$meta.id"
    label 'process_single'

    conda "${moduleDir}/environment.yml"
    container "${ workflow.containerEngine == 'singularity' && !task.ext.singularity_pull_docker_container ?
        'https://community-cr-prod.seqera.io/docker/registry/v2/blobs/sha256/eb/eb3700531c7ec639f59f084ab64c05e881d654dcf829db163539f2f0b095e09d/data' :
        'community.wave.seqera.io/library/biopython:1.84--3318633dad0031e7' }"

    input:
    // One of msa_dir and msa_archive is set, the other is []; input_fasta is optional. The fixed names
    // keep a user's file name out of the script. msa_dir_state is there for the task hash only.
    tuple val(meta), path(msa_dir, stageAs: 'msas_in'), path(msa_archive, stageAs: 'msas.tar.gz'), path(input_fasta, stageAs: 'input.fasta'), val(msa_dir_state)
    path id_registry
    path pre_universe_fasta
    path pre_universe_sha256
    path benchmark_ids
    path post_common
    val max_unmapped_fraction
    val max_ambiguous_fraction
    val min_universe_coverage

    output:
    tuple val(meta), path("msas"), emit: msas

    tuple val("${task.process}"), val('python'), eval("python --version 2>&1 | sed 's/Python //g'"), emit: versions_python, topic: versions
    tuple val("${task.process}"), val('biopython'), eval("python -c \"import importlib.metadata; print(importlib.metadata.version('biopython'))\""), emit: versions_biopython, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    def msas = msa_dir ? 'msas_in' : 'msas.tar.gz'
    def inputFastaArg = input_fasta ? '--input_fasta input.fasta' : ''
    def minCoverageArg = min_universe_coverage ? "--min_universe_coverage ${min_universe_coverage}" : ''
    """
    export PYTHONPATH="\$PWD:\${PYTHONPATH:-}"
    prepare_run.py \\
        --msas ${msas} \\
        --output_dir msas \\
        --id_registry ${id_registry} \\
        --pre_universe_fasta ${pre_universe_fasta} \\
        --pre_universe_sha256 ${pre_universe_sha256} \\
        --max_unmapped_fraction ${max_unmapped_fraction} \\
        --max_ambiguous_fraction ${max_ambiguous_fraction} \\
        ${inputFastaArg} \\
        ${minCoverageArg}
    """

    stub:
    """
    mkdir msas
    touch msas/family_1.faa
    """
}
