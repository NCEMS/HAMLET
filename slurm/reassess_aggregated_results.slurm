#!/bin/bash
#SBATCH --job-name=reassess_aggregated_results
#SBATCH --partition=basic
#SBATCH --account=ncems_cr_default
#SBATCH --nodes=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=24:00:00
#SBATCH --output=/storage/group/epo2/default/ims86/git_repos/HAMLET/reports/reassess_aggregated_results_slurm_%j.log

set -euo pipefail

HAMLET=/storage/group/epo2/default/ims86/git_repos/HAMLET
cd "$HAMLET"

source /storage/group/epo2/default/ims86/miniconda3/etc/profile.d/conda.sh
set +u
conda activate meti_env
set -u

python3 src/python/reassess_aggregated_results.py
