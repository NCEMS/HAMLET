#!/bin/bash
#SBATCH --job-name=prefetch_batch07_01
#SBATCH --partition=standard
#SBATCH --account=ncems_cr_default
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=10
#SBATCH --mem=32G
#SBATCH --time=48:00:00
#SBATCH --output=/storage/group/epo2/default/ims86/git_repos/HAMLET/slurm/logs/%x_%j.log

set -euo pipefail

HAMLET=/storage/group/epo2/default/ims86/git_repos/HAMLET
HAMLET_MINICONDA=/storage/group/epo2/default/ims86/miniconda3
PXD_LIST="$HAMLET/assets/pxd_lists/full_pipeline_pxds_07_batch01.txt"
DEST_DIR=/scratch/ims86/full_pipeline_pxds_07_batch01

mkdir -p "$DEST_DIR" "$HAMLET/slurm/logs"

export CONDA_ENVS_PATH="$HAMLET_MINICONDA/envs"
export CONDA_PKGS_DIRS="$HAMLET_MINICONDA/pkgs"
source "$HAMLET_MINICONDA/etc/profile.d/conda.sh"
set +u
conda activate meti_env
set -u

python "$HAMLET/src/python/bulk_prefetch_mzml.py" \
  --pxd-list "$PXD_LIST" \
  --dest-dir "$DEST_DIR" \
  --concurrency 10 \
  --use-aria2c \
  --aria2c-threads 4 \
  --pride-cache "$HAMLET/pride_survey/pride_cache" \
  --summary-json "$DEST_DIR/prefetch_batch07_01_summary.json"
