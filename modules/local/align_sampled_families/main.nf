process ALIGN_SAMPLED_FAMILIES {
    tag "sampled_families"
    label 'process_medium'

    conda "${moduleDir}/environment.yml"
    container "${ workflow.containerEngine == 'singularity' && !task.ext.singularity_pull_docker_container ?
        'https://depot.galaxyproject.org/singularity/famsa:2.4.1--h9ee0642_0' :
        'biocontainers/famsa:2.4.1--h9ee0642_0' }"

    input:
    path sampled_fasta

    output:
    path "alignments", emit: alignments

    tuple val("${task.process}"), val('famsa'), eval("famsa -help 2>&1 | sed '2!d;s/.*version //;s/ .*//'"), emit: versions_famsa, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    // Up to 200 evenly spaced members are enough for a profile, and keep large families fast.
    """
    cat > align.sh <<'END'
    name="\$(basename "\$(dirname "\$1")")_\$(basename "\$1" .faa)"
    step=\$(( (\$(grep -c '>' "\$1") + 199) / 200 ))
    awk -v step="\$step" '/^>/ { keep = (n++ % step == 0) } keep' "\$1" > "subset/\$name.faa"
    famsa -t 1 "subset/\$name.faa" "alignments/\$name.afa"
    END
    mkdir subset alignments
    find -L ${sampled_fasta} -name '*.faa' | sort | xargs -P ${task.cpus} -n 1 sh -e align.sh
    """

    stub:
    """
    mkdir alignments
    touch alignments/pfam_PF00001.afa
    """
}
