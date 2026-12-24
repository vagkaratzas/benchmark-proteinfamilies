process DOWNLOAD_HAMAP {
    tag "hamap:${params.hamap_version}"
    label 'process_download'

    conda "${moduleDir}/environment.yml"
    container "${ workflow.containerEngine == 'singularity' && !task.ext.singularity_pull_docker_container ?
        'https://community-cr-prod.seqera.io/docker/registry/v2/blobs/sha256/b6/b6e4e94f370c4d114dab139af62d198ab9c4e17890c003a0ff1925debff3bdd0/data' :
        'community.wave.seqera.io/library/coreutils_curl_findutils_gawk_pruned:9519e0e7fb12fe3a' }"

    output:
    path "hamap_alignments", emit: alignments

    tuple val("${task.process}"), val('curl'), eval("curl --version | head -n1 | sed 's/^curl //; s/ .*//'"), emit: versions_curl, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    """
    curl -fL --retry 3 --proto '=https,file' --proto-redir '=https' -o hamap_alignments.tar.gz '${params.hamap_latest_link}'
    mkdir -p extract hamap_alignments
    # -k fails on a member that would overwrite another, however its path is spelled (x, ./x).
    tar -xzkf hamap_alignments.tar.gz -C extract
    # The move below flattens the archive: a second file of the same name would replace the first.
    find extract -type f -name '*.msa' | awk -F/ '\$NF in seen { print "Two files named " \$NF ": " seen[\$NF] " and " \$0 > "/dev/stderr"; bad = 1 } { seen[\$NF] = \$0 } END { exit bad }'
    find extract -type f -name '*.msa' -exec mv -t hamap_alignments/ {} +
    rm -rf extract hamap_alignments.tar.gz
    find hamap_alignments -type f -name '*.msa' -print -quit | grep -q .
    """

    stub:
    """
    mkdir -p hamap_alignments
    cat > hamap_alignments/MF_00001.msa <<'EOF'
    >stub_hamap_seq
    MAAA
    EOF
    """
}
