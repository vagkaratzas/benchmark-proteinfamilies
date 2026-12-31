include { VALIDATE_POST_SAMPLESHEET } from '../subworkflows/local/validate_post_samplesheet/main'
include { shellWouldExpand          } from '../subworkflows/local/validate_post_samplesheet/main'
include { VERIFY_UNIVERSE           } from '../modules/local/verify_universe/main'
include { SCORE_SAMPLES             } from '../subworkflows/local/score_samples/main'
include { REPORT_BENCHMARK          } from '../subworkflows/local/report_benchmark/main'

def preFile(path) {
    def found = file(path, glob: false, checkIfExists: true)
    if (shellWouldExpand(found)) {
        error "The full path of a PRE file must not contain any of \$ * ? [ ] { } \\ : ${found}"
    }
    return found
}

// Path, size and time of every file, folders included.
def fileStates(paths) {
    def files = []
    paths.each { path -> path.isDirectory() ? path.eachFileRecurse { inner -> files << inner } : files << path }
    return files.collect { entry -> "${entry} ${entry.size()} ${entry.lastModified()}".toString() }.sort()
}

//
// POST scores tool runs against the universe PRE built, and ranks them.
//
// It is deliberately tool-agnostic: no hardcoded database layers, file extensions or protein-ID
// formats, and no assumption that a tool emits anything beyond one MSA per family. Identity comes
// from the PRE registry, never from the shape of the IDs a tool happened to write.
//
workflow POST {

    take:
    post_samplesheet
    pre_id_registry
    pre_universe_fasta
    pre_universe_sha256
    pre_sampled_metadata
    pre_sampled_fasta_dir
    match_threshold
    association_threshold
    max_unmapped_fraction
    max_ambiguous_fraction
    min_intersection_size
    min_universe_coverage
    scorecard_weights
    skip_multiqc

    main:
    VALIDATE_POST_SAMPLESHEET( post_samplesheet )

    // The PRE outputs are read once and shared by every downstream module. They are value
    // channels so each one is re-emitted for every sample instead of being consumed by the first.
    def pre_files  = [pre_id_registry, pre_universe_fasta, pre_universe_sha256, pre_sampled_metadata, pre_sampled_fasta_dir].collect { path -> preFile(path) }
    def pre_states = fileStates(pre_files)
    def registry   = pre_files[0]
    ch_universe      = channel.value(pre_files[1])
    ch_universe_sha  = channel.value(pre_files[2])
    ch_metadata      = channel.value(pre_files[3])
    ch_sampled_fasta = channel.value(pre_files[4])

    // Nextflow puts bin/ on PATH, not PYTHONPATH, so the two shared libraries are staged as
    // ordinary path inputs and re-exported onto PYTHONPATH inside each module's script block.
    ch_benchmark_ids = channel.value(file("${projectDir}/bin/benchmark_ids.py", checkIfExists: true))
    ch_post_common   = channel.value(file("${projectDir}/bin/post_common.py", checkIfExists: true))

    VERIFY_UNIVERSE(
        registry,
        ch_universe,
        ch_universe_sha,
        ch_metadata,
        ch_sampled_fasta,
        ch_benchmark_ids,
        ch_post_common,
        file("${projectDir}/bin/prepare_benchmark_fasta.py", checkIfExists: true)
    )

    // Scoring takes the registry from the check, so no row is scored before it has passed.
    ch_registry = VERIFY_UNIVERSE.out.note.map { note ->
        if (note.trim()) {
            log.warn note.trim()
        }
        registry
    }

    ch_multiqc_config  = channel.value(file("${projectDir}/assets/multiqc_config.yml", checkIfExists: true))
    ch_comparison_meta = channel.value([id: 'comparison', tool: 'comparison'])

    // These two are optional. An unset param must reach the script block as an empty string,
    // because the modules test it for truthiness to decide whether to pass the CLI flag at all.
    min_universe_coverage_cli = min_universe_coverage == null ? '' : min_universe_coverage
    scorecard_weights_cli     = scorecard_weights == null ? '' : scorecard_weights.toString()

    //
    // Score every run in the samplesheet against the curated originals.
    //
    SCORE_SAMPLES(
        VALIDATE_POST_SAMPLESHEET.out,
        ch_registry,
        ch_universe,
        ch_universe_sha,
        ch_metadata,
        ch_sampled_fasta,
        match_threshold,
        association_threshold,
        max_unmapped_fraction,
        max_ambiguous_fraction,
        min_intersection_size,
        min_universe_coverage_cli,
        scorecard_weights_cli
    )

    //
    // Rank the runs against each other and render the report.
    //
    REPORT_BENCHMARK(
        SCORE_SAMPLES.out.edgelist,
        SCORE_SAMPLES.out.scorecard,
        SCORE_SAMPLES.out.metrics,
        SCORE_SAMPLES.out.summary,
        SCORE_SAMPLES.out.coverage,
        SCORE_SAMPLES.out.curated,
        SCORE_SAMPLES.out.runtime,
        SCORE_SAMPLES.out.decoys,
        SCORE_SAMPLES.out.mqc,
        ch_metadata,
        ch_sampled_fasta,
        ch_universe,
        ch_universe_sha,
        ch_benchmark_ids,
        ch_post_common,
        ch_multiqc_config,
        ch_comparison_meta,
        skip_multiqc
    )

    // Tasks read the PRE files in place, after VERIFY_UNIVERSE: a PRE rerun into that folder meanwhile
    // would mix two universes in one report.
    REPORT_BENCHMARK.out.comparison.subscribe { _comparison ->
        if (fileStates(pre_files) != pre_states) {
            error "The PRE files changed while POST was reading them: do not use these results, run POST again"
        }
    }

    emit:
    comparison = REPORT_BENCHMARK.out.comparison
    scorecard  = SCORE_SAMPLES.out.scorecard
}
