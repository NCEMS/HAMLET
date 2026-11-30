#!/bin/bash
#SBATCH --job-name=PXD067317_search_retry
#SBATCH --partition=basic
#SBATCH --account=ncems_cr_default
#SBATCH --nodes=1
#SBATCH --cpus-per-task=10
#SBATCH --mem=128G
#SBATCH --time=24:00:00
#SBATCH --output=/storage/group/epo2/default/ims86/git_repos/HAMLET/HAMLETruns/PXD067317_prefetched/slurm_search_retry_%j.log

set -euo pipefail

HAMLET=/storage/group/epo2/default/ims86/git_repos/HAMLET
RUN_DIR=/storage/group/epo2/default/ims86/git_repos/HAMLET/HAMLETruns/PXD067317_prefetched
PXD=PXD067317
TAXONOMY_DIR=/storage/group/epo2/default/ims86/git_repos/HAMLET/assets/taxonomy

# Reuse the mzML files/fetch_inventory.json already produced by bulk_prefetch_mzml.py.
CENTRAL_MZML_DIR=/scratch/ims86/prefetch_test100

# search-only retry after an OOM/inactivity-timeout DIA-NN failure: re-run just
# the search stage with the bumped nextflow.config search memory, reusing the
# prior run's aggregated results for every other section.
EXISTING_RESULTS_DIR="$RUN_DIR/results"
OUTDIR="$RUN_DIR/results_search_retry"

mkdir -p "$RUN_DIR" "$OUTDIR"
cd "$RUN_DIR"

source /storage/group/epo2/default/ims86/miniconda3/etc/profile.d/conda.sh
set +u
conda activate meti_env
set -u

for reference in "$TAXONOMY_DIR/nodes.dmp" "$TAXONOMY_DIR/names.dmp"; do
    if [[ ! -r "$reference" || ! -s "$reference" ]]; then
        echo "ERROR: Missing reference: $reference" >&2
        exit 1
    fi
done

nextflow -log "$RUN_DIR/nextflow_search_retry.log" run "$HAMLET/main.nf" \
  -profile roar_basic,casanovo_group_storage \
  -w "$RUN_DIR/work_search_retry" \
  --pxd "$PXD" \
  --mode 'search only' \
  --num_gpus 0 \
  --update_from_existing true \
  --existing_results_dir "$EXISTING_RESULTS_DIR" \
  --outdir "$OUTDIR" \
  --stage_manifest "$OUTDIR/pipeline_stage_manifest.json" \
  --central_mzml_dir "$CENTRAL_MZML_DIR" \
  -resume
