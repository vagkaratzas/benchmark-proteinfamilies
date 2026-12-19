process CALCULATE_RUNTIME {
    tag "$meta.id"
    label 'process_single'

    conda "${moduleDir}/environment.yml"
    container "${ workflow.containerEngine == 'singularity' && !task.ext.singularity_pull_docker_container ?
        'https://community-cr-prod.seqera.io/docker/registry/v2/blobs/sha256/eb/eb3700531c7ec639f59f084ab64c05e881d654dcf829db163539f2f0b095e09d/data' :
        'community.wave.seqera.io/library/biopython:1.84--3318633dad0031e7' }"

    input:
    // trace is [] when the samplesheet row has none; the fixed name keeps a user's file name out of the script.
    tuple val(meta), path(trace, stageAs: 'trace.txt')

    output:
    tuple val(meta), path("runtime.tsv"), emit: runtime

    tuple val("${task.process}"), val('python'), eval("python --version 2>&1 | sed 's/Python //g'"), emit: versions_python, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    def traceArg = trace ? '--trace trace.txt' : ''
    """
    calculate_runtime.py \\
        --sample '${meta.id}' \\
        --tool '${meta.tool}' \\
        --output runtime.tsv \\
        ${traceArg}
    """

    stub:
    """
    touch runtime.tsv
    """
}
