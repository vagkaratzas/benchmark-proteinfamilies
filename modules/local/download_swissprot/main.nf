process DOWNLOAD_SWISSPROT {
    tag "swissprot:${params.swissprot_version}"
    label 'process_download'

    conda "${moduleDir}/environment.yml"
    container "${ workflow.containerEngine == 'singularity' && !task.ext.singularity_pull_docker_container ?
        'https://community-cr-prod.seqera.io/docker/registry/v2/blobs/sha256/b6/b6e4e94f370c4d114dab139af62d198ab9c4e17890c003a0ff1925debff3bdd0/data' :
        'community.wave.seqera.io/library/coreutils_curl_findutils_gawk_pruned:9519e0e7fb12fe3a' }"

    output:
    path "uniprot_sprot.fasta", emit: fasta

    tuple val("${task.process}"), val('curl'), eval("curl --version | head -n1 | sed 's/^curl //; s/ .*//'"), emit: versions_curl, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    """
    curl -fL --retry 3 --proto '=https,file' --proto-redir '=https' -o uniprot_sprot.fasta.gz '${params.swissprot_latest_link}'
    gzip -dc uniprot_sprot.fasta.gz > uniprot_sprot.fasta
    rm -f uniprot_sprot.fasta.gz
    test -s uniprot_sprot.fasta
    """

    stub:
    """
    cat > uniprot_sprot.fasta <<'EOF'
    >stub_swissprot_seq
    MAAA
    EOF
    """
}
