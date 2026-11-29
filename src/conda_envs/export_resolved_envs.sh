#!/usr/bin/env bash

set -euo pipefail

output_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

meti_prefix="${METI_ENV_PREFIX:-/storage/work/ims86/.conda/envs/meti_env}"
search_prefix="${SEARCH_ENV_PREFIX:-/storage/work/ims86/.conda/envs/search_env}"
casanovo_prefix="${CASANOVO_ENV_PREFIX:-/scratch/ims86/HAMLETruns/casanovo_env}"
cascadia_prefix="${CASCADIA_ENV_PREFIX:-/storage/work/ims86/.conda/envs/cascadia_env}"

export_environment() {
    local name="$1"
    local prefix="$2"
    local output="${output_dir}/${name}_resolved.yml"
    local temporary="${output}.tmp"

    if [[ ! -d "${prefix}/conda-meta" ]]; then
        printf 'Conda environment not found: %s\n' "${prefix}" >&2
        return 1
    fi

    conda env export --prefix "${prefix}" \
        | awk -v name="${name}" '
            NR == 1 && /^name:/ { $0 = "name: " name }
            !/^prefix: / { print }
        ' > "${temporary}"
    mv "${temporary}" "${output}"
    printf 'Exported %s from %s\n' "${output}" "${prefix}"
}

export_environment meti_env "${meti_prefix}"
export_environment search_env "${search_prefix}"
export_environment casanovo_env "${casanovo_prefix}"
export_environment cascadia_env "${cascadia_prefix}"