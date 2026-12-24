process DOWNLOAD_PANTHER {
    tag "panther:${params.panther_version}"
    label 'process_download'

    conda "${moduleDir}/environment.yml"
    container "${ workflow.containerEngine == 'singularity' && !task.ext.singularity_pull_docker_container ?
        'https://community-cr-prod.seqera.io/docker/registry/v2/blobs/sha256/b6/b6e4e94f370c4d114dab139af62d198ab9c4e17890c003a0ff1925debff3bdd0/data' :
        'community.wave.seqera.io/library/coreutils_curl_findutils_gawk_pruned:9519e0e7fb12fe3a' }"

    output:
    // Named for the database, not the release: the version lives in the `tag` and in
    // --panther_version, so bumping a release does not rename an output channel.
    path "panther", emit: alignments

    tuple val("${task.process}"), val('curl'), eval("curl --version | head -n1 | sed 's/^curl //; s/ .*//'"), emit: versions_curl, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    """
    echo "[WARN] The PANTHER FASTA/MSA archive is large; ensure the work directory and --outdir have sufficient storage." >&2
    curl -fL --retry 3 --proto '=https,file' --proto-redir '=https' -o panther.tgz '${params.panther_latest_link}'
    mkdir -p extract panther
    # -k fails on a member that would overwrite another, however its path is spelled (x, ./x).
    tar -xzkf panther.tgz -C extract
    # The move below flattens the archive: a second file of the same name would replace the first.
    find extract -type f -name '*.fasta' | awk -F/ '\$NF in seen { print "Two files named " \$NF ": " seen[\$NF] " and " \$0 > "/dev/stderr"; bad = 1 } { seen[\$NF] = \$0 } END { exit bad }'
    find extract -type f -name '*.fasta' -exec mv -t panther/ {} +
    rm -rf extract panther.tgz
    find panther -type f -name '*.fasta' -print -quit | grep -q .
    """

    stub:
    """
    mkdir -p panther
    cat > panther/PTHR00001.fasta <<'EOF'
    >stub_panther_seq
    MAAA
    EOF
    """
}
