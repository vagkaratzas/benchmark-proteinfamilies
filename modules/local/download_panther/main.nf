process DOWNLOAD_PANTHER {
    tag "panther:${params.panther_version}"
    label 'process_download'

    conda "${moduleDir}/environment.yml"
    // TODO: pin a SHA-digested container that provides curl + tar + gzip (+ python for pfam).
    // Left unset deliberately: no digest could be resolved or verified offline, and shipping an
    // unverified image would fail at runtime under -profile docker/singularity. Use -profile conda,
    // or supply the database paths directly, until this is pinned.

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
    # tar would write a repeated member over the first one.
    if tar -tzf panther.tgz | sort | uniq -d | grep .; then echo "Repeated members in panther.tgz" >&2; exit 1; fi
    tar -xzf panther.tgz -C extract
    # The move below flattens the archive: a second file of the same name would replace the first.
    find extract -type f -name '*.fasta' | awk -F/ '\$NF in seen { print "Two files named " \$NF ": " seen[\$NF] " and " \$0 > "/dev/stderr"; bad = 1 } { seen[\$NF] = \$0 } END { exit bad }'
    find extract -type f -name '*.fasta' -exec mv {} panther/ \\;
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
