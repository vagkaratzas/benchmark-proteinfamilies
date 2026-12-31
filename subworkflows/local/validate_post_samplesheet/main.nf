// Nextflow stages inputs with an unescaped `ln`, so the shell would expand these in a path and could
// stage another file: arm[1].tar.gz becomes arm1.tar.gz. `glob: false` alone does not prevent it.
def shellWouldExpand(path) {
    return '$*?[]{}\\'.toList().any { character -> path.toString().contains(character) }
}

//
// Parse and validate the POST samplesheet: sample,tool,msa_dir,clustering_tsv,input_fasta,trace,
// families_before_merging,merged_families,initial_clustering,min_cluster_size
//
// Emits one [ meta, msa_dir, clustering_tsv, input_fasta, trace, families_before_merging, merged_families,
// initial_clustering, min_cluster_size ] tuple per row.
// `msa_dir` and `families_before_merging` are each a directory of one file per family, or a .tar.gz / .tgz of it.
// All but `msa_dir` are optional: `input_fasta` is the FASTA the tool consumed, `trace` its Nextflow trace file,
// `merged_families` its table of merges and `initial_clustering` the clusters its families started from. They arrive as
// `[]` when absent, which is how a Nextflow `path` input models "no file".
//
// Every check here fails the whole run rather than dropping the offending row. A silently skipped
// row would produce a benchmark report that simply omits a tool, which reads as a legitimate
// result -- the failure mode this pipeline exists to avoid.
//
// The channel is built in `emit:` rather than assigned to a variable first: with a single output,
// `nextflow lint` wants the emit unnamed, and an unnamed emit does not count as a use of the
// variable, so the intermediate would then lint as dead.
//
workflow VALIDATE_POST_SAMPLESHEET {

    take:
    samplesheet

    emit:
    channel.fromPath(samplesheet, glob: false, checkIfExists: true)
        // The whole samplesheet at once, so `seen` can span it: duplicate detection is impossible if
        // rows are checked one at a time.
        .flatMap { sheet ->
            def rows = sheet.splitCsv(header: true, quote: '"')
            if (!rows) {
                error "POST samplesheet has no rows: ${sheet}"
            }
            // Of two columns with one name only the last would be read.
            def columns = sheet.splitCsv(limit: 1, quote: '"')[0]
            if (columns.toSet().size() < columns.size()) {
                error "POST samplesheet has two columns of one name: ${columns.join(',')}"
            }
            // An unknown column, or a field past the last column, would be dropped without a word.
            def unknown = columns - ['sample', 'tool', 'msa_dir', 'clustering_tsv', 'input_fasta', 'trace', 'families_before_merging', 'merged_families', 'initial_clustering', 'min_cluster_size']
            if (unknown) {
                error "POST samplesheet has unknown columns: ${unknown.join(',')}"
            }
            sheet.splitCsv(quote: '"').eachWithIndex { fields, index ->
                if (fields.size() > columns.size()) {
                    error "POST samplesheet line ${index + 1} has ${fields.size()} fields for ${columns.size()} columns"
                }
            }
            def seen = [] as Set
            rows.collect { row ->
                def sample = row.sample?.toString()?.trim()
                def tool = row.tool?.toString()?.trim()
                def msa_dir = row.msa_dir?.toString()?.trim()
                def clustering_tsv = row.clustering_tsv?.toString()?.trim()
                def input_fasta = row.input_fasta?.toString()?.trim()
                def trace_file = row.trace?.toString()?.trim()
                def families_before = row.families_before_merging?.toString()?.trim()
                def merged_families = row.merged_families?.toString()?.trim()
                def initial_clustering = row.initial_clustering?.toString()?.trim()
                def min_cluster_size = row.min_cluster_size?.toString()?.trim() ?: ''

                if (!sample) {
                    error "POST samplesheet row is missing required sample"
                }
                // `sample` keys the per-run publishDir and every join downstream, so a duplicate
                // would have two runs silently overwrite each other's outputs.
                if (!seen.add(sample)) {
                    error "POST samplesheet sample must be unique; duplicate: ${sample}"
                }
                if (!tool) {
                    error "POST samplesheet row ${sample} is missing required tool"
                }
                // The report's own folders beside the per-run ones; some file systems ignore case.
                if (sample.toLowerCase() in ['comparison', 'multiqc']) {
                    error "POST samplesheet sample '${sample}' is the name of a report folder; choose another"
                }
                // msa_dir is the sole membership source -- there is nothing to fall back on, so a
                // row without one cannot be scored at all.
                if (!msa_dir) {
                    error "POST samplesheet row ${sample} is missing required msa_dir"
                }

                // Both name publish folders and reach shell scripts.
                [sample: sample, tool: tool].each { column, value ->
                    if (!(value ==~ /[A-Za-z0-9][A-Za-z0-9_.-]*/)) {
                        error "POST samplesheet ${column} '${value}' must start with a letter or digit and hold only letters, digits and _ . -"
                    }
                }

                def msas = file(msa_dir, glob: false, checkIfExists: true)
                def clustering = clustering_tsv ? file(clustering_tsv, glob: false, checkIfExists: true) : []
                def consumed = input_fasta ? file(input_fasta, glob: false, checkIfExists: true) : []
                def trace = trace_file ? file(trace_file, glob: false, checkIfExists: true) : []
                def before = families_before ? file(families_before, glob: false, checkIfExists: true) : []
                def merges = merged_families ? file(merged_families, glob: false, checkIfExists: true) : []
                def initial = initial_clustering ? file(initial_clustering, glob: false, checkIfExists: true) : []
                [msa_dir: msas, clustering_tsv: clustering, input_fasta: consumed, trace: trace, families_before_merging: before, merged_families: merges, initial_clustering: initial].each { column, path ->
                    if (path && shellWouldExpand(path)) {
                        error "POST samplesheet row ${sample}: the full path of ${column} must not contain any of \$ * ? [ ] { } \\ : ${path}"
                    }
                }
                [msa_dir: msas, families_before_merging: before].each { column, path ->
                    if (path && !path.isDirectory() && !(path.isFile() && path.name ==~ /.+\.(tar\.gz|tgz)/)) {
                        error "POST samplesheet row ${sample}: ${column} must be a directory or a .tar.gz / .tgz file: ${path}"
                    }
                }
                if (clustering && !clustering.isFile()) {
                    error "POST samplesheet row ${sample}: clustering_tsv must be a file: ${clustering_tsv}"
                }
                if (consumed && !consumed.isFile()) {
                    error "POST samplesheet row ${sample}: input_fasta must be a file: ${input_fasta}"
                }

                if (trace && !trace.isFile()) {
                    error "POST samplesheet row ${sample}: trace must be a file: ${trace_file}"
                }
                if (merges && !merges.isFile()) {
                    error "POST samplesheet row ${sample}: merged_families must be a file: ${merged_families}"
                }
                // The table names the source families only; their members are in the other column.
                if (merges && !before) {
                    error "POST samplesheet row ${sample}: merged_families needs families_before_merging"
                }
                if (initial && !initial.isFile()) {
                    error "POST samplesheet row ${sample}: initial_clustering must be a file: ${initial_clustering}"
                }
                // Without the size, clusters that the tool never used would count as starting clusters.
                if (initial ? !(min_cluster_size ==~ /[1-9][0-9]*/) : min_cluster_size) {
                    error "POST samplesheet row ${sample}: initial_clustering and min_cluster_size (a whole number from 1) go together"
                }

                tuple(
                    [id: sample, tool: tool],
                    msas,
                    clustering,
                    consumed,
                    trace,
                    before,
                    merges,
                    initial,
                    min_cluster_size
                )
            }
        }
}
