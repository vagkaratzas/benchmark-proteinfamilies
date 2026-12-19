process DOWNLOAD_HAMAP {
    tag "hamap:${params.hamap_version}"
    label 'process_download'

    conda "${moduleDir}/environment.yml"
    // TODO: pin a SHA-digested container that provides curl + tar + gzip (+ python for pfam).
    // Left unset deliberately: no digest could be resolved or verified offline, and shipping an
    // unverified image would fail at runtime under -profile docker/singularity. Use -profile conda,
    // or supply the database paths directly, until this is pinned.

    output:
    path "hamap_alignments", emit: alignments

    tuple val("${task.process}"), val('curl'), eval("curl --version | head -n1 | sed 's/^curl //; s/ .*//'"), emit: versions_curl, topic: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    """
    curl -fL --retry 3 --proto '=https,file' --proto-redir '=https' -o hamap_alignments.tar.gz '${params.hamap_latest_link}'
    mkdir -p extract hamap_alignments
    # tar would write a repeated member over the first one.
    if tar -tzf hamap_alignments.tar.gz | sort | uniq -d | grep .; then echo "Repeated members in hamap_alignments.tar.gz" >&2; exit 1; fi
    tar -xzf hamap_alignments.tar.gz -C extract
    # The move below flattens the archive: a second file of the same name would replace the first.
    find extract -type f -name '*.msa' | awk -F/ '\$NF in seen { print "Two files named " \$NF ": " seen[\$NF] " and " \$0 > "/dev/stderr"; bad = 1 } { seen[\$NF] = \$0 } END { exit bad }'
    find extract -type f -name '*.msa' -exec mv {} hamap_alignments/ \\;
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
