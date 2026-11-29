# src/bash - Pipeline Utilities

This folder contains utility scripts for the HAMLET annotator pipeline.

## Main Setup

**Use `bash src/setup.sh` from the repository root after cloning.**

This script:
1. Initializes pinned submodules, including nested RunAssessor and Peptonizer.
2. Installs Miniconda if absent (then requests a restart), or initializes existing Conda.
3. Creates/updates four environments: `meti_env`, `search_env`, `cascadia_env`, `casanovo_env`.
4. Installs patched Peptonizer in `meti_env` and required search binaries/JARs.
5. Obtains reference assets and checks imports and required commands.

Do not update shared environments while pipeline jobs are using them.
See the [main installation guide](../../README.md#installation) for credentials,
model/taxonomy requirements, and site-specific environment paths.

## v3.0.1 execution

Select one of five modes: `full`, `runassessor only`, `organism only`,
`search only`, `agentic only`. Quote names containing spaces.
The three partial analysis modes stop after writing the aggregate JSON.

```bash
conda activate meti_env
nextflow run main.nf --pxd PXD000070 --mode 'search only' \
  --conda_base "$(conda info --base)" --num_gpus 0 \
  --update_from_existing true --existing_results_dir /path/to/prior/results \
  --outdir /path/to/new/results -resume
```

Updates preserve untouched aggregate sections even without their original
source files. If the prior aggregate is missing, reconstruction uses available
stage outputs. Agentic-only instead reads a flat `--aggregated_results_dir`.
See the [mode reference](../../README.md#pipeline-modes-and-updating-existing-results).

### install_search_tools.sh

Setup uses `--required` for SAGE, PTM-Shepherd, dotnet, and DIA-NN.
PTM-Shepherd is a JAR invoked with Java, not a `ptm_shepherd` executable.
Use `bash src/bash/install_search_tools.sh /path/to/env --all` to additionally
attempt optional FragPipe/MSFragger installation. Required install failures
return a nonzero exit status.

## Specialized Utilities

### sage_run_per_file_closed_search.sh
**For Advanced Users Only**

Specialized script for running SAGE closed searches with per-file PTM constraints. This handles:
- Resource configuration (single-threaded execution to prevent stack overflow)
- Per-file search execution
- Progress tracking and logging

This is NOT part of the standard setup; it's available for users who need fine-grained control over SAGE search parameters.

## Deprecated Scripts (Deleted)

- `setup_containers.sh` - Deprecated (container-free pipeline)
- `install_miniconda.sh` - Merged into `setup.sh`
- `setup_meti_env.sh` - Merged into `setup.sh`
- `setup_pipeline_envs.sh` - Merged into `setup.sh`

---

**For setup instructions, see:** [README.md](../../README.md#installation).
