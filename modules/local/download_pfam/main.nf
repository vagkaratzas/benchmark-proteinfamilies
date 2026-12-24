process DOWNLOAD_PFAM {
    tag "pfam:${params.pfam_version}"
    label 'process_download'

    conda "${moduleDir}/environment.yml"
    container "${ workflow.containerEngine == 'singularity' && !task.ext.singularity_pull_docker_container ?
        'https://community-cr-prod.seqera.io/docker/registry/v2/blobs/sha256/b6/b6e4e94f370c4d114dab139af62d198ab9c4e17890c003a0ff1925debff3bdd0/data' :
        'community.wave.seqera.io/library/coreutils_curl_findutils_gawk_pruned:9519e0e7fb12fe3a' }"

    output:
    path "pfam", emit: alignments

    tuple val("${task.process}"), val('curl'), eval("curl --version | head -n1 | sed 's/^curl //; s/ .*//'"), emit: versions_curl, topic: versions
    tuple val("${task.process}"), val('python'), eval("python --version 2>&1 | sed 's/Python //g'"), emit: versions_python, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    """
    curl -fL --retry 3 --proto '=https,file' --proto-redir '=https' -o Pfam-A.seed.gz '${params.pfam_latest_link}'
    split_pfam_seed.py --input Pfam-A.seed.gz --output-dir pfam
    rm -f Pfam-A.seed.gz
    find pfam -type f -name '*.sto' -print -quit | grep -q .
    """

    stub:
    """
    mkdir -p pfam
    cat > pfam/PF00001.sto <<'EOF'
    # STOCKHOLM 1.0
    stub_pfam_seq MAAA
    //
    EOF
    """
}
