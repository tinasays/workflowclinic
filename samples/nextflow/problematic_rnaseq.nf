nextflow.enable.dsl=2

params.reads = "./data/*.fastq.gz"
params.outdir = "./results"

Channel
    .fromPath(params.reads)
    .set { reads_ch }

process FASTQC {
    input:
    path reads

    output:
    path "*.html"

    script:
    """
    fastqc ${reads}
    """
}

process MULTIQC {
    publishDir "./results/multiqc"

    script:
    """
    multiqc .
    """
}

workflow {
    FASTQC(reads_ch)
    MULTIQC()
}

