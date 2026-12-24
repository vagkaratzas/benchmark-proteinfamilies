include { SAMPLE_DECOY_POOL       } from '../../../modules/local/sample_decoy_pool/main'
include { DIAMOND_MAKEDB          } from '../../../modules/nf-core/diamond/makedb/main'
include { DIAMOND_BLASTP          } from '../../../modules/nf-core/diamond/blastp/main'
include { ALIGN_SAMPLED_FAMILIES  } from '../../../modules/local/align_sampled_families/main'
include { SEARCH_FAMILY_PROFILES  } from '../../../modules/local/search_family_profiles/main'
include { IDENTIFY_UNIPROT_DECOYS } from '../../../modules/local/identify_uniprot_decoys/main'
include { COMBINE_DECOY_FASTA     } from '../../../modules/local/combine_decoy_fasta/main'

//
// Add negative controls to the benchmark universe: SwissProt proteins that belong in no family,
// so a tool that over-recruits can be caught doing it.
//
// A decoy must not be related to a sampled family (recruiting it would be correct) nor to another
// decoy (together they would be a real family). A random pool is therefore searched against the
// families and against itself with DIAMOND, and with a profile of each family, which finds
// relatives too distant for a sequence search.
//
workflow GENERATE_DECOYS {

    take:
    curated_fasta        // combined_db.faa: every sampled curated sequence
    curated_fasta_folder // sampled_fasta/: the same sequences, one FASTA per family
    curated_registry     // id_registry.tsv for the curated (non-decoy) sequences
    swissprot            // SwissProt FASTA, the decoy source
    num_decoys
    pool_factor          // candidates drawn per decoy asked for
    seed

    main:
    SAMPLE_DECOY_POOL(
        swissprot.map { sp -> [[id: 'decoy_pool'], sp] },
        curated_fasta,
        num_decoys.toInteger() * pool_factor.toInteger(),
        seed
    )

    DIAMOND_MAKEDB( SAMPLE_DECOY_POOL.out.search_db, [], [], [] )
    DIAMOND_BLASTP(
        SAMPLE_DECOY_POOL.out.pool,
        DIAMOND_MAKEDB.out.db,
        6,
        'qseqid sseqid evalue bitscore'
    )

    ALIGN_SAMPLED_FAMILIES( curated_fasta_folder )
    SEARCH_FAMILY_PROFILES( SAMPLE_DECOY_POOL.out.pool, ALIGN_SAMPLED_FAMILIES.out.alignments )

    IDENTIFY_UNIPROT_DECOYS(
        SAMPLE_DECOY_POOL.out.pool,
        DIAMOND_BLASTP.out.txt,
        SEARCH_FAMILY_PROFILES.out.hits,
        num_decoys
    )

    // The registry is extended with the decoy rows here, so `source_type` is recorded by PRE
    // rather than being guessed from an ID shape downstream.
    COMBINE_DECOY_FASTA( curated_fasta, IDENTIFY_UNIPROT_DECOYS.out.decoys, curated_registry )

    emit:
    fasta           = COMBINE_DECOY_FASTA.out.fasta
    registry        = COMBINE_DECOY_FASTA.out.registry
    universe_sha256 = COMBINE_DECOY_FASTA.out.universe_sha256
    // Not `log`: that name is taken by Nextflow's own logger and shadowing it fails at parse time.
    dedup_log       = COMBINE_DECOY_FASTA.out.log
}
