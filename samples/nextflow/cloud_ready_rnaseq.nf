nextflow.enable.dsl=2

params.reads = "s3://demo-bucket/rnaseq/*.fastq.gz"
params.outdir = "s3://demo-bucket/results"

Channel
    .fromPath(params.reads)
    .set { reads_ch }

process FASTQC {
    container "biocontainers/fastqc:0.12.1--0"
    publishDir "${params.outdir}/fastqc"

    input:
    path reads

    output:
    path "*.html"

    script:
    """
    fastqc ${reads}
    """
}

workflow {
    FASTQC(reads_ch)
}

