process SEARCH_FAMILY_PROFILES {
    tag "$meta.id"
    label 'process_medium'

    conda "${moduleDir}/environment.yml"
    container "${ workflow.containerEngine == 'singularity' && !task.ext.singularity_pull_docker_container ?
        'https://depot.galaxyproject.org/singularity/hmmer:3.4--hb6cb901_4' :
        'biocontainers/hmmer:3.4--hb6cb901_4' }"

    input:
    tuple val(meta), path(pool)
    path alignments

    output:
    tuple val(meta), path("profile_hits.tbl"), emit: hits

    tuple val("${task.process}"), val('hmmer'), eval("hmmsearch -h | sed '2!d;s/^# HMMER *//;s/ .*//'"), emit: versions_hmmer, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    def args = task.ext.args ?: ''
    """
    mkdir profiles
    find -L ${alignments} -name '*.afa' | sort > alignments.txt
    xargs -P ${task.cpus} -I{} sh -c 'n=\$(basename "\$1" .afa); hmmbuild --amino --cpu 1 -n "\$n" "profiles/\$n.hmm" "\$1" > /dev/null' _ {} < alignments.txt

    # One single-threaded search per profile scales better than hmmsearch's own threads.
    find profiles -name '*.hmm' | sort > profiles.txt
    xargs -P ${task.cpus} -I{} sh -c 'hmmsearch --cpu 0 --noali ${args} --tblout "\$1.tbl" "\$1" ${pool} > /dev/null' _ {} < profiles.txt
    sed 's/\$/.tbl/' profiles.txt | xargs sed '/^#/d' > profile_hits.tbl
    """

    stub:
    """
    touch profile_hits.tbl
    """
}
