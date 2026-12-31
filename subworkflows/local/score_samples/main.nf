include { SCORE_RUN } from '../../../modules/local/score_run/main'

// Nextflow hashes an input directory by its own path, size and time, so -resume would reuse the MSAs
// scored before an edit in place. Files are told apart as Nextflow does it: name, size and time.
def directoryState(directory) {
    return directory.listFiles().collect { entry -> "${entry.name} ${entry.size()} ${entry.lastModified()}".toString() }.sort().join('\n').md5()
}

//
// Score each tool run against the curated originals, one task per samplesheet row; nothing here
// compares runs to each other (that is REPORT_BENCHMARK's job).
//
// Every metric is a set intersection on `universe_id` strings resolved through the PRE registry,
// which score_run.py does once per run, before any score. A row its gates reject publishes nothing.
//
workflow SCORE_SAMPLES {

    take:
    samples          // [ meta, msa_dir (directory or tar.gz), clustering_tsv, input_fasta, trace, families_before, merged_families, initial_clustering, min_cluster_size ] per samplesheet row
    registry         // PRE id_registry.tsv
    universe         // PRE combined_decoy.faa
    universe_sha256  // PRE universe.sha256
    metadata         // PRE sampled_metadata.csv
    sampled_fasta    // PRE sampled_fasta/
    match_threshold
    association_threshold
    max_unmapped_fraction
    max_ambiguous_fraction
    min_intersection_size
    min_universe_coverage
    scorecard_weights

    main:
    // The scripts score_run.py imports; the last two are libraries.
    ch_scoring_scripts = channel.value([
        'prepare_run', 'calculate_runtime', 'calculate_sequence_stats', 'calculate_db_sequence_coverage',
        'analyze_recruited_decoys', 'calculate_jaccard_similarity', 'calculate_db_family_coverage',
        'calculate_family_metrics', 'analyze_splits_merges', 'analyze_missed_families', 'calculate_merge_retention',
        'compute_scorecard', 'investigate_matched_originals', 'benchmark_ids', 'post_common'
    ].collect { name -> file("${projectDir}/bin/${name}.py", checkIfExists: true) })

    SCORE_RUN(
        samples.map { meta, msas, clustering_tsv, input_fasta, trace, families_before, merged_families, initial_clustering, min_cluster_size ->
            def states = [msas, families_before].findAll { path -> path && path.isDirectory() }.collect { path -> directoryState(path) }.join(' ')
            msas.isDirectory()
                ? [ meta, msas, [], clustering_tsv, input_fasta, trace, families_before, merged_families, initial_clustering, min_cluster_size, states ]
                : [ meta, [], msas, clustering_tsv, input_fasta, trace, families_before, merged_families, initial_clustering, min_cluster_size, states ]
        },
        sampled_fasta,
        metadata,
        registry,
        universe,
        universe_sha256,
        ch_scoring_scripts,
        match_threshold,
        association_threshold,
        max_unmapped_fraction,
        max_ambiguous_fraction,
        min_intersection_size,
        min_universe_coverage,
        scorecard_weights
    )

    SCORE_RUN.out.stderr.subscribe { meta, stderr ->
        stderr.readLines().findAll { line -> line.startsWith('Warning: ') }.each { line -> log.warn "${meta.id}: ${line - 'Warning: '}" }
    }

    emit:
    edgelist  = SCORE_RUN.out.edgelist
    metrics   = SCORE_RUN.out.metrics
    summary   = SCORE_RUN.out.summary
    coverage  = SCORE_RUN.out.coverage
    curated   = SCORE_RUN.out.curated
    runtime   = SCORE_RUN.out.runtime
    scorecard = SCORE_RUN.out.scorecard
    decoys    = SCORE_RUN.out.decoys
    // Not the family metrics: MultiQC keys a table row by sample, so it would show one family per run.
    mqc       = SCORE_RUN.out.mqc
}
