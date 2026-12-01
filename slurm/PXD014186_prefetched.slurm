#!/bin/bash
#SBATCH --job-name=PXD014186_prefetched
#SBATCH --partition=standard
#SBATCH --account=ncems_cr_default
#SBATCH --nodes=1
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=10
#SBATCH --mem=64G
#SBATCH --time=48:00:00
#SBATCH --output=/storage/group/epo2/default/ims86/git_repos/HAMLET/HAMLETruns/PXD014186_prefetched/slurm_%j.log

set -euo pipefail

HAMLET=/storage/group/epo2/default/ims86/git_repos/HAMLET
RUN_DIR=/storage/group/epo2/default/ims86/git_repos/HAMLET/HAMLETruns/PXD014186_prefetched
PXD=PXD014186
TAXONOMY_DIR=/storage/group/epo2/default/ims86/git_repos/HAMLET/assets/taxonomy
CASCADIA_MODEL=/storage/group/epo2/default/ims86/git_repos/HAMLET/assets/cascadia.ckpt

# Reuse the mzML files/fetch_inventory.json already produced by bulk_prefetch_mzml.py,
# instead of HAMLET's own spectral_files dir, so fetch_pxd sees them as already fetched
# and skips re-downloading/re-converting. max_raw_files now defaults to null (no cap) in
# nextflow.config, so it's intentionally omitted below.
CENTRAL_MZML_DIR=/scratch/ims86/full_pipeline_pxds_07_batch01

mkdir -p "$RUN_DIR"
cd "$RUN_DIR"

source /storage/group/epo2/default/ims86/miniconda3/etc/profile.d/conda.sh
set +u
conda activate meti_env
set -u

for reference in "$TAXONOMY_DIR/nodes.dmp" "$TAXONOMY_DIR/names.dmp" "$CASCADIA_MODEL"; do
    if [[ ! -r "$reference" || ! -s "$reference" ]]; then
        echo "ERROR: Missing reference: $reference" >&2
        exit 1
    fi
done

nextflow -log "$RUN_DIR/nextflow.log" run "$HAMLET/main.nf" \
  -profile roar_basic,roar_basic_gpu,casanovo_group_storage \
  -w "$RUN_DIR/work" \
  --pxd "$PXD" \
  --outdir "$RUN_DIR/results" \
  --stage_manifest "$RUN_DIR/results/pipeline_stage_manifest.json" \
  --central_mzml_dir "$CENTRAL_MZML_DIR" \
  --mode full \
  --run_llm_extraction true \
  -resume
