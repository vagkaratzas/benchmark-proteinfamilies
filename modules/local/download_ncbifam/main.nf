process DOWNLOAD_NCBIFAM {
    tag "ncbifam:${params.ncbifam_version}"
    label 'process_download'

    conda "${moduleDir}/environment.yml"
    container "${ workflow.containerEngine == 'singularity' && !task.ext.singularity_pull_docker_container ?
        'https://community-cr-prod.seqera.io/docker/registry/v2/blobs/sha256/b6/b6e4e94f370c4d114dab139af62d198ab9c4e17890c003a0ff1925debff3bdd0/data' :
        'community.wave.seqera.io/library/coreutils_curl_findutils_gawk_pruned:9519e0e7fb12fe3a' }"

    output:
    path "ncbifam", emit: alignments

    tuple val("${task.process}"), val('curl'), eval("curl --version | head -n1 | sed 's/^curl //; s/ .*//'"), emit: versions_curl, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    """
    curl -fL --retry 3 --proto '=https,file' --proto-redir '=https' -o hmm_PGAP.SEED.tgz '${params.ncbifam_latest_link}'
    mkdir -p extract ncbifam
    # -k fails on a member that would overwrite another, however its path is spelled (x, ./x).
    tar -xzkf hmm_PGAP.SEED.tgz -C extract
    # The move below flattens the archive: a second file of the same name would replace the first.
    find extract -type f -name '*.SEED' | awk -F/ '\$NF in seen { print "Two files named " \$NF ": " seen[\$NF] " and " \$0 > "/dev/stderr"; bad = 1 } { seen[\$NF] = \$0 } END { exit bad }'
    find extract -type f -name '*.SEED' -exec mv -t ncbifam/ {} +
    rm -rf extract hmm_PGAP.SEED.tgz
    find ncbifam -type f -name '*.SEED' -print -quit | grep -q .
    """

    stub:
    """
    mkdir -p ncbifam
    cat > ncbifam/NF000001.1.SEED <<'EOF'
    >stub_ncbifam_seq
    MAAA
    EOF
    """
}
