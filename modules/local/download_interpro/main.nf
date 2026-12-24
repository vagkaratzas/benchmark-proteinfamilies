process DOWNLOAD_INTERPRO {
    tag "interpro:${params.interpro_release}"
    label 'process_download'

    conda "${moduleDir}/environment.yml"
    container "${ workflow.containerEngine == 'singularity' && !task.ext.singularity_pull_docker_container ?
        'https://community-cr-prod.seqera.io/docker/registry/v2/blobs/sha256/b6/b6e4e94f370c4d114dab139af62d198ab9c4e17890c003a0ff1925debff3bdd0/data' :
        'community.wave.seqera.io/library/coreutils_curl_findutils_gawk_pruned:9519e0e7fb12fe3a' }"

    output:
    path "ParentChildTreeFile.txt", emit: hierarchy
    path "interpro.xml.gz"       , emit: mapping

    tuple val("${task.process}"), val('curl'), eval("curl --version | head -n1 | sed 's/^curl //; s/ .*//'"), emit: versions_curl, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    """
    curl -fL --retry 3 --proto '=https,file' --proto-redir '=https' -o ParentChildTreeFile.txt '${params.interpro_hierarchy_latest_link}'
    curl -fL --retry 3 --proto '=https,file' --proto-redir '=https' -o interpro.xml.gz '${params.interpro_mapping_latest_link}'
    test -s ParentChildTreeFile.txt
    test -s interpro.xml.gz
    """

    stub:
    """
    cat > ParentChildTreeFile.txt <<'EOF'
    IPR000001::Stub root
    --IPR000002::Stub family
    EOF
    cat > interpro.xml <<'EOF'
    <?xml version="1.0" encoding="UTF-8"?>
    <interprodb>
      <interpro id="IPR000002" type="Family" short_name="StubFam" protein_count="1">
        <member_list>
          <db_xref db="PFAM" dbkey="PF00001" name="Stub PFAM family"/>
        </member_list>
      </interpro>
    </interprodb>
    EOF
    gzip -c interpro.xml > interpro.xml.gz
    """
}
