process GET_SIZE_DISTRIBUTIONS {
    tag "${metas.size()} runs"
    label 'process_single'

    conda "${moduleDir}/environment.yml"
    container "${ workflow.containerEngine == 'singularity' && !task.ext.singularity_pull_docker_container ?
        'docker://quay.io/biocontainers/pandas@sha256:3a2c607b31c9f34dcdefb7045dd23063091f55c78050530b79c4755335fb7ba7' :
        'quay.io/biocontainers/pandas@sha256:3a2c607b31c9f34dcdefb7045dd23063091f55c78050530b79c4755335fb7ba7' }"

    input:
    // Every run in one task: starting Python with its pandas costs more than the work itself.
    val metas
    path similarity_files, stageAs: 'edgelists/edgelist_??.tsv'
    path metadata_file
    path pre_universe_fasta
    path pre_universe_sha256
    path benchmark_ids
    path post_common

    output:
    path("runs/*/size_distributions.txt"), emit: log
    path("runs/*/matched_metadata.tsv")  , emit: matched
    path("runs/*/unmatched_metadata.tsv"), emit: unmatched

    tuple val("${task.process}"), val('python'), eval("python --version 2>&1 | sed 's/Python //g'"), emit: versions_python, topic: versions
    tuple val("${task.process}"), val('pandas'), eval("python -c \"import importlib.metadata; print(importlib.metadata.version('pandas'))\""), emit: versions_pandas, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    """
    export PYTHONPATH="\$PWD:\${PYTHONPATH:-}"
    get_size_distributions.py \\
        --metadata_file ${metadata_file} \\
        --similarity_files ${similarity_files} \\
        --pre_universe_fasta ${pre_universe_fasta} \\
        --pre_universe_sha256 ${pre_universe_sha256} \\
        --output_dir runs \\
        --samples ${metas*.id.join(' ')} \\
        --tools ${metas*.tool.join(' ')}
    """

    stub:
    """
    for run in ${metas*.id.join(' ')}; do
        mkdir -p runs/\$run
        touch runs/\$run/size_distributions.txt runs/\$run/matched_metadata.tsv runs/\$run/unmatched_metadata.tsv
    done
    """
}
