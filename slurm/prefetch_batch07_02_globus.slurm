#!/bin/bash
#SBATCH --job-name=prefetch_batch07_02_globus
#SBATCH --partition=standard
#SBATCH --account=ncems_cr_default
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=10
#SBATCH --mem=64G
#SBATCH --time=48:00:00
#SBATCH --output=/storage/group/epo2/default/ims86/git_repos/HAMLET/slurm/logs/%x_%j.log

set -euo pipefail

HAMLET=/storage/group/epo2/default/ims86/git_repos/HAMLET
HAMLET_MINICONDA=/storage/group/epo2/default/ims86/miniconda3
PXD_LIST="$HAMLET/assets/pxd_lists/full_pipeline_pxds_07_batch02.txt"
DEST_DIR=/scratch/ims86/full_pipeline_pxds_07_batch02
GLOBUS_SOURCE_COLLECTION="47772002-3e5b-4fd3-b97c-18cee38d6df2"
GLOBUS_DESTINATION_COLLECTION="${GLOBUS_DESTINATION_COLLECTION:-12ac89e9-51be-47d9-8fc0-e1d552951b90}"

mkdir -p "$DEST_DIR" "$HAMLET/slurm/logs"

if [[ -z "${GLOBUS_CLI_BIN:-}" ]]; then
    if globus_executable=$(command -v globus); then
        GLOBUS_CLI_BIN="$(dirname "$globus_executable")"
    else
        GLOBUS_CLI_BIN="$HOME/.local/share/hamlet-globus-cli/bin"
    fi
fi

export CONDA_ENVS_PATH="$HAMLET_MINICONDA/envs"
export CONDA_PKGS_DIRS="$HAMLET_MINICONDA/pkgs"
source "$HAMLET_MINICONDA/etc/profile.d/conda.sh"
set +u
conda activate meti_env
set -u
export PATH="$GLOBUS_CLI_BIN:$PATH"
command -v globus >/dev/null || {
    echo "ERROR: Globus CLI not found; set GLOBUS_CLI_BIN to its bin directory." >&2
    exit 1
}
globus whoami >/dev/null
globus ls "$GLOBUS_SOURCE_COLLECTION:/" --format json >/dev/null
globus ls "$GLOBUS_DESTINATION_COLLECTION:$DEST_DIR/" --format json >/dev/null

python -u "$HAMLET/src/python/bulk_prefetch_mzml.py" \
  --pxd-list "$PXD_LIST" \
  --dest-dir "$DEST_DIR" \
    --download-concurrency 10 \
    --conversion-concurrency 10 \
  --use-globus \
  --globus-source-collection "$GLOBUS_SOURCE_COLLECTION" \
  --globus-destination-collection "$GLOBUS_DESTINATION_COLLECTION" \
  --globus-destination-base "$DEST_DIR" \
  --pride-cache "$HAMLET/pride_survey/pride_cache" \
  --summary-json "$DEST_DIR/prefetch_batch07_02_globus_${SLURM_JOB_ID}_summary.json"
