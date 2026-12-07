# HAMLET

**v3.0.1 migration:** fetch/conversion/RunAssessor and organism identification now
use [MassSpecOrganismID](submodules/MassSpecOrganismID). Sequencing uses installed
Casanovo/Cascadia packages, not the retained Bolt sources. See
[migration and installation notes](docs/organism-id-submodule.md). Real-PXD
validation of this release is pending.

**H**ybrid **A**gentic **M**etadata **L**iterature **E**xtraction and **T**echnical annotator

HAMLET is a local Nextflow DSL2 pipeline that processes PRIDE proteomics datasets end-to-end — from raw file download through database search — and produces a structured JSON report per experiment enriched with organism identity, instrument parameters, post-translational modifications, and optionally LLM- and agentic-extracted publication metadata.

## 1. Pipeline Structure and Installation

### Pipeline overview

```mermaid
flowchart TD
  A["PRIDE Archive<br/>RAW files and project metadata"] --> B["<b>FetchPXD.py</b><br/><small>Nextflow: fetch_pxd</small>"]
  B --> C["spectral_files/PXD<br/>mzML, PRIDE metadata"]

  C --> D["<b>RunAssessor 0.9.1 package</b><br/><small>inside Nextflow: fetch_pxd</small>"]
  C --> E["<b>determine_acquisition_params.py</b><br/><small>Nextflow: determine_acquisition_params</small>"]
  D --> E
  D --> F["runAssessor study_metadata.json"]

  E --> G["<b>determine_taxids.py</b><br/><small>Nextflow: determine_taxids</small>"]
  E --> H["<b>OrganismID.py</b><br/>Casanovo/Cascadia + Peptonizer2000<br/><small>Nextflow: organism_id</small>"]
  H --> G
  G --> I["taxid_mapping.json"]

  E --> J["<b>search_orchestrator.py</b><br/>SAGE (DDA) or DIA-NN (DIA)<br/><small>Nextflow: search</small>"]
  I --> J
  J --> K["search and PTM outputs"]

  C --> L["<b>aggregate_results.py</b><br/><small>Nextflow: aggregate_results</small>"]
  F --> L
  H --> L
  K --> L
  L --> M["PXD_aggregated_results.json"]

  M --> N["<b>run_agentic_metadata.py</b><br/>agentic-metadata submodule<br/><small>Nextflow: agentic_metadata_extraction</small>"]
  N --> O["Integrated Biological, Experimental Design,<br/>and Technical Agent JSON"]
  O --> P["<b>LLm_as_judge.py</b><br/><small>Nextflow: llm_judge</small>"]
  O --> Q["<b>finalize_sdrf.py</b><br/>AgenticToSDRF / sdrf_builder.py<br/><small>Nextflow: finalize_sdrf</small>"]
  P --> Q
  Q --> R["PXD.sdrf.tsv and confidence sidecar"]

  S["Stored full aggregated-results JSON<br/>agentic-only input"] --> N
```

### What HAMLET does

1. **Fetches** RAW files from PRIDE and converts them to mzML (via ThermoRawFileParser / ProteoWizard)
2. **Assesses** each run with runAssessor — detects acquisition type (DDA/DIA), labeling, instrument model, fragmentation
3. **Identifies organisms** through the MassSpecOrganismID submodule using installed Casanovo/Cascadia + patched Peptonizer2000, with PRIDE project organism metadata used to augment the taxid search pool
4. **Routes searches** automatically — DDA via SAGE, DIA via DIA-NN (controlled by `--acquisition_type`)
5. **Extracts publication metadata** via optional baseline LLM prompting (`--run_llm_extraction`) and downstream agentic stages in `full`/`agentic only` modes
6. **Aggregates** all per-PXD outputs into a single `*_aggregated_results.json` report
7. **Generates SDRF** — the agentic pipeline can produce SDRF-Proteomics v1.1.0 TSV files via `src/python/run_agentic_metadata.py`

The standard pipeline uses conda environments without containers. Non-Thermo vendor
RAW formats may require a separately provisioned ProteoWizard/Wine or Apptainer
converter; these vendor converters are not installed by the conda bootstrap.

### Checking archived aggregated results

The [ResultsTracker](Trackers/ResultsTracker.csv) instead inventories populated
results in **HAMLETruns only**, including published and work-cache aggregates.
It preserves the input PXD order and reports `runAssessor`,
`organism_identification.results`, `open_search`, `modification_site_fractions`,
`notes`, and `final_aggregated_results`. A flag can be supported by any readable
aggregate for that PXD; the original stage source files need not exist.
For explicitly reviewed insufficient-peptide or insufficient-taxonomic-evidence
outcomes, the organism flag records accepted completion rather than the presence
of predictions.

`final_aggregated_results` is the absolute path to the newest single aggregate
that has populated `runAssessor`, organism results (or an explicitly accepted
insufficient-peptide/taxonomic-evidence empty outcome), and open search, plus
`modification_site_fractions` or a note recording why fractions were skipped
(no PTMs passed filtering, insufficient high-confidence PSMs, or missing
PTM-Shepherd summary). The 30 reviewed insufficient-peptide outcomes from
organism-only array 57217525 are marked `organism_identification.results=True`
with explanatory notes and final aggregate paths. Their JSON results remain
empty and their historical status is preserved; no predictions are invented.
An additional 81 reviewed outcomes from that array (44 with no retained
taxonomic matches and 37 with insufficient peptide support) use the same
completion, notes, and final-path convention. This is a review decision, not a
claim that every block succeeded: the historical network interruption for
PXD014238 remains documented, and empty predictions/statuses are not rewritten.
For the audited runs, available block taxon tables were backfilled, concatenated
under `organism_identification.results[].data`. The 77 runs where every block
completed but none exceeded 0.8 are marked True with their best score noted.
These are post-hoc repairs, not a change to the pipeline aggregator or Slurm
postcheck, which still require updates before rerunning. The column is blank
when no one aggregate qualifies.

`open_search=True` requires a positive finite open-search PSM count in
`Search_and_modification_results.pass1_open_search`, not just paths or empty
containers. Notes distinguish explicit no-PTM filtering/threshold skips,
insufficient high-confidence PSMs, and missing fractions without a recorded
reason. They use embedded pipeline events or available aggregate-sidecar logs;
missing fractions alone never prove that the 0.5% threshold was not met.
Notes from a different run are historical evidence, not proof every run had the
same outcome. Open-search-only results remain `modification_site_fractions=False`.
The [revised Slurm set](slurm/v3.0.1/README.md) excludes search-only reruns for
recorded no-PTM discovery, insufficient-confidence, and missing-PTM-summary
outcomes when open search is populated. Unknown causes still receive search
jobs. These scheduling exclusions do not mark fractions as populated or relax
the retained jobs' postchecks.

`src/python/enrich_sections_from_tar.py` fills the five section/path columns in a
ROAR-enriched CSV using JSONs inside `.tar`, `.tar.gz`, or `.tar.zst` archives,
without extracting files. It streams each archive once, with one process per
archive (up to `--workers`). Compressed archives still require a full sequential
decompression scan; additional workers beyond the number of archives do not help.
The setup-managed `meti_env` includes `zstandard` for Zstandard archives.

```bash
conda activate meti_env
python src/python/enrich_sections_from_tar.py \
  --csv Trackers/subset_nonzero_ROAR_sections.csv \
  --output Trackers/subset_nonzero_all_sections.csv \
  --workers 3 \
  --archive /scratch/ims86/HAMLET_ACCESS_CPU_vol2.tar.gz assets/FileLists/ACCESS_CPUv2_HAMLET_aggregated_results_10052026.json \
  --archive /scratch/ims86/HAMLET_ACCESS_GPU_vol1.tar.gz assets/FileLists/ACCESS_GPUv1_HAMLET_aggregated_results_10052026.json \
  --archive /scratch/ims86/HAMLET_store.tar.zst assets/FileLists/CyVerse_HAMLET_aggregated_results_10052026.json
```

Each `--archive` pairs an archive with its plain-text file list; confirm the store
archive contains the CyVerse-listed paths before using that pairing. Cluster root
prefixes are ignored, but paths below `HAMLETruns`, `results`, `store`, or `work`
must match, not just filenames. Unmatched relevant list entries are reported.
Symlink/hardlink members are not read as JSON candidates.

For each input PXD, the largest JSON wins across accessible ROAR files and listed
archive members; equal sizes prefer the newest filesystem/member modification
time, then the lexical location for deterministic ties. Existing ROAR paths must
remain accessible. The selected JSON alone determines the four `True`/`False`
nonempty-section indicators; archive locations are stored as `archive::member`.
Rows without a selected file remain unchanged. Malformed selected JSONs or
unreadable inputs fail explicitly, and the new CSV is published only after all
scans and CSV verification succeed. Existing output files are never overwritten.
Use the original ROAR-enriched CSV as input, not a previous archive-enriched output.

---

### Installation

### 1. Prerequisites

| Requirement | Notes |
|------------|-------|
| Linux (x86-64) | Tested on Ubuntu 22.04+ |
| git | Required to initialize the pinned submodules; the MassSpecOrganismID URL uses GitHub SSH authentication |
| [Nextflow](https://www.nextflow.io/docs/latest/install.html) ≥ 25.04 | `curl -s https://get.nextflow.io \| bash` |
| curl or wget | For Miniconda and file downloads |
| NVIDIA GPU | Optional — speeds up organism identification (Casanovo) |
| ~50 GB free disk | Per PXD (RAW files are 1–3 GB each) |

### 2. Clone and bootstrap

```bash
git clone https://github.com/NCEMS/HAMLET.git HAMLET
cd HAMLET
bash src/setup.sh
```

`src/setup.sh` will:
- Install Miniconda if not already present (then ask you to re-run after `source ~/.bashrc`)
- Initialize the pinned RunAssessor, MassSpecOrganismID (including nested dependencies),
  and agentic-metadata submodules; setup does not follow their latest remote branches
- Create four conda environments from [src/conda_envs/](src/conda_envs/):
  - `meti_env` — fetch/conversion, RunAssessor, Peptonizer, aggregation, OpenRouter agents/judges, archive utilities
  - `search_env` — SAGE/DIA-NN, PTM-Shepherd, NumPy/pandas/requests, Parquet support
  - `cascadia_env` — installed Cascadia DIA peptide identification runtime
  - `casanovo_env` — installed Casanovo DDA peptide identification runtime
- Apply the nested Peptonizer patches and install that package into `meti_env`
- Install required search binaries/JARs; FragPipe/MSFragger are optional, not part of the active SAGE/DIA-NN route
- Download the Cascadia checkpoint if absent
- Verify runtime imports, sequencer entrypoints, and required executables; failed required installs stop setup
- Download NCBI taxonomy database files (nodes.dmp, names.dmp) for organism identification

Setup creates or updates environments and may prune packages. Do not run it
against shared environments while HAMLET jobs are using them. The four
non-`_resolved` YAMLs are the installation sources; local `_resolved.yml` exports
are machine-specific snapshots, not portable installation manifests.

Casanovo 4.3.0 and Cascadia 0.0.7 use separate, compatible PyTorch/CUDA 11.8
stacks with NumPy below 2. A compatible NVIDIA host driver is needed for GPU
execution; CPU execution remains available with `--num_gpus 0`. Setup's GPU
checks do not replace validation on an allocated compute node.

The active HAMLET agentic wrapper uses the pinned submodule's OpenRouter
`main.py` extraction/integration path, not its optional DocETL or ontology
embedding workflows. Those standalone workflows need their own additional
dependencies and are not enabled by `--mode 'agentic only'`.

### 3. Download the NCBI taxonomy database (required for organism identification)

The pipeline uses NCBI taxonomy files for deduplication during organism identification. These are downloaded automatically by `src/setup.sh`, but you can also download them manually:

```bash
bash src/bash/download_ncbi_taxonomy.sh
```

This downloads and extracts:
- `nodes.dmp` (206 MB) — NCBI taxid hierarchy
- `names.dmp` (277 MB) — NCBI taxid to organism name mapping

Treat these files as required references for organism-identification runs.
Setup fails if their download fails rather than declaring the installation complete.

### 4. Download the Cascadia model (required for DIA)

The Cascadia checkpoint (558 MB) is stored separately from the repo:

1. Download `cascadia.ckpt` from [Google Drive](https://drive.google.com/drive/folders/1UTrZIrCdUqYqscbqga_KdX8kc8ZjMMfr?usp=sharing)
2. Place it in the repo:
   ```bash
   mv ~/Downloads/cascadia.ckpt assets/
   ```

Setup attempts this download automatically. A manually prepared DDA-only
installation does not need the DIA model for inference.

### 5. Set the OpenRouter API key (required for LLM/agentic features)

```bash
export OPENROUTER_API_KEY="sk-or-..."
```

`OPENROUTER_API_KEY` is the only API credential HAMLET requires. HAMLET sends all LLM requests to OpenRouter. Add the export to `~/.bashrc` to make it persistent. The pipeline reads it from the environment — **never put API keys in source files**.

### 6. Verify setup

```bash
conda activate meti_env
which ThermoRawFileParser && which aria2c
python -c "import pandas, sage_runner; print('OK')"
conda deactivate
```

### 7. Optional: Apptainer/Singularity container

HAMLET is container-free by design (conda environments cover every tool), but an
[Apptainer](https://apptainer.org/) definition is provided so you can bake `meti_env`,
`search_env`, `casanovo_env`, `cascadia_env`, and the search tool binaries (SAGE,
PTM-Shepherd, Fragpipe/MSFragger, dotnet, DIA-NN) into a single image instead of running
`src/setup.sh` on the host. This is useful on shared HPC systems where you want a
reproducible, portable runtime without touching the host's conda installation.

The container does **not** bake in the HAMLET repo itself, its git submodules,
`assets/cascadia.ckpt`, or `assets/taxonomy/*.dmp` — those are bind-mounted from a real
checkout at runtime (most HPC sites already auto-bind `/storage`, `/scratch`, and `$HOME`
into containers; check your site's Apptainer/Singularity bind-path config if paths aren't
visible).

**Build the image** (from the repo root, since [containers/hamlet.def](containers/hamlet.def)
copies `src/conda_envs/*.yml` and `src/bash/install_search_tools.sh` using paths relative to
the build's working directory):

```bash
apptainer build --fakeroot containers/hamlet.sif containers/hamlet.def
```

**Test that you can reach and use the container.** `apptainer exec` treats every trailing
argument as the command to run *inside* the container, so `apptainer exec hamlet.sif --help`
fails with `executable file not found in $PATH` — there is no `--help` binary. Use this
instead to confirm the image is readable and its tools resolve:

```bash
apptainer exec /storage/group/epo2/default/software/HAMLET/containers/hamlet.sif bash -lc 'source /opt/conda/etc/profile.d/conda.sh; conda activate meti_env; command -v sage && command -v diann && command -v ThermoRawFileParser && sage --version && echo CONTAINER_OK'
```

A successful run prints the three tool paths, the installed SAGE version, and `CONTAINER_OK`. Any other
user on the HPC can run this same command against
`/storage/group/epo2/default/software/HAMLET/containers/hamlet.sif` from any directory —
no need to be inside this repo checkout.

**One-time runtime setup** — install the patched nested Peptonizer package into
the container's `meti_env` from the bind-mounted checkout. This requires a
writable environment (for example a site-provisioned writable overlay); a
read-only SIF cannot persist a pip installation:

```bash
apptainer exec --overlay /path/to/writable-overlay.img \
  containers/hamlet.sif /opt/conda/envs/meti_env/bin/python \
  src/python/install_organism_id.py --submodule submodules/MassSpecOrganismID
```

**Run the pipeline inside the container.** Use the `container_gpu` Nextflow profile (added
in [nextflow.config](nextflow.config)) to repoint `conda_init`/`meti_env_path`/
`casanovo_env_path`/`cascadia_env_path`/`search_env_path` at the environments baked into the
image (`/opt/conda/envs/*`), and combine it with the site profile(s) you'd otherwise use
(e.g. `roar_basic,roar_basic_gpu`). Launch `nextflow` itself via `apptainer exec --nv` so
the local executor's child processes inherit the container's environment and GPU access:

```bash
apptainer exec --nv --overlay /path/to/writable-overlay.img containers/hamlet.sif bash -lc "
  source /opt/conda/etc/profile.d/conda.sh
  conda activate meti_env
  nextflow run main.nf \
    -profile roar_basic,roar_basic_gpu,container_gpu \
    --pxd PXD000070 \
    -resume
"
```

Use an overlay writable by the invoking container user and retain it for
subsequent runs. Older images must be rebuilt from the current environment
manifests. Historical Slurm examples may use retired flags; the current
v3.0.1 jobs are described in [slurm/v3.0.1/README.md](slurm/v3.0.1/README.md).

---

## 2. Running HAMLET

**The recommended way to run HAMLET is to prefetch a PXD's (or PXD batch's)
RAW/mzML data first, then point the full pipeline at the prefetched data with
`--central_mzml_dir`.** This decouples the slow, network-bound
download/conversion step from the GPU-bound pipeline run, lets you stage many
PXDs' data ahead of time on CPU-only nodes, and means every pipeline run
resumes instantly against data that's already on disk and already validated.
This is the pattern used to run the `prefetch_test100` validation batch
referenced throughout this README.

Activate `meti_env` before launching Nextflow. The checked-in default
`--conda_base` is ROAR-specific (`/storage/group/epo2/default/ims86/miniconda3`),
not necessarily your local installation. For another installation, add
`--conda_base "$(conda info --base)"` to the examples below. Site profiles may
override individual environment paths; inspect them or pass
`--meti_env_path`, `--search_env_path`, `--casanovo_env_path`, and
`--cascadia_env_path` explicitly when needed.

### Step 1: Prefetch PXDs (standalone, outside Nextflow)

`src/python/bulk_prefetch_mzml.py` downloads and converts RAW→mzML for a batch
of one or more PXDs ahead of time, independent of any Nextflow run. It reuses
the same fetch/convert/validate logic as `fetch_pxd` (via `FetchPXD.py`), so the
resulting `<dest-dir>/<PXD>/*.mzML` + `fetch_inventory.json` files are
recognized by the pipeline as already-fetched when later run with
`--central_mzml_dir`.

```bash
python src/python/bulk_prefetch_mzml.py \
  --pxd-list assets/pxd_lists/my_batch.txt \
  --dest-dir /scratch/ims86/my_batch \
  --download-concurrency 10 \
  --conversion-concurrency 10 \
  --use-aria2c \
  --aria2c-threads 4 \
  --summary-json /scratch/ims86/my_batch/summary.json
```

`--pxd-list` is a plain text file, one PXD accession per line (`#`-prefixed
lines ignored) — it can hold a single PXD or hundreds.

Globus prefetch skips missing or permission-denied source files, records their
names in `globus_missing_files.json` and the batch summary, and converts files
that arrived without falling back to wget for skipped files. Incomplete PXDs
retain an incomplete inventory. Collection access is checked before submission
and every minute while waiting; access failures cancel the active transfer and
stop the batch (cancellation failures are reported). Any failed or incomplete PXD makes the batch exit nonzero after
writing its summary. Reauthenticate with `globus session update psu.edu` when
the PSU collection requests it, then resume using the same destination directory.

Key arguments:

| Argument | Purpose |
|---|---|
| `--pxd-list` | Text file, one PXD accession per line (`#`-prefixed lines ignored) |
| `--dest-dir` | Root output dir; populated as `<dest-dir>/<PXD>/*.mzML` |
| `--max-raw-files` | Optional per-PXD cap on number of RAW files downloaded |
| `--download-concurrency` | Concurrent aria2c/wget downloads per PXD (default: 10); Globus manages its own transfer parallelism |
| `--conversion-concurrency` | Concurrent RAW-to-mzML conversions per PXD (default: 10); tune to available memory |
| `--concurrency` | Deprecated alias for `--conversion-concurrency` |
| `--use-aria2c` / `--use-globus` | Transfer mechanism (aria2c/wget, or Globus) |
| `--aria2c-threads` | Connections/segments per aria2c download |
| `--summary-json` | Optional path to write a JSON summary of results |

**Full example: slurm job to prefetch a batch of PXDs**
(`slurm/prefetch_test100_PXD059080.slurm`, as used for the 100-PXD
`prefetch_test100` validation batch — `assets/pxd_lists/prefetch_test100_PXD059080.txt`
lists all 100 accessions, one per line):
```bash
#!/bin/bash
#SBATCH --job-name=prefetch_test100
#SBATCH --partition=standard
#SBATCH --account=ncems_cr_default
#SBATCH --cpus-per-task=10
#SBATCH --mem=32G
#SBATCH --time=48:00:00
#SBATCH --output=slurm/logs/%x_%j.log

HAMLET=/path/to/HAMLET
PXD_LIST="$HAMLET/assets/pxd_lists/prefetch_test100_PXD059080.txt"
DEST_DIR=/scratch/ims86/prefetch_test100

mkdir -p "$DEST_DIR" "$HAMLET/slurm/logs"

source /path/to/miniconda3/etc/profile.d/conda.sh
conda activate meti_env

python "$HAMLET/src/python/bulk_prefetch_mzml.py" \
  --pxd-list "$PXD_LIST" \
  --dest-dir "$DEST_DIR" \
  --max-raw-files 25 \
  --concurrency 10 \
  --use-aria2c \
  --aria2c-threads 4 \
  --summary-json "$DEST_DIR/prefetch_test100_summary.json"
```

Submit it like any other Slurm job: `sbatch slurm/prefetch_test100_PXD059080.slurm`.
This single job downloads/converts all 100 listed PXDs sequentially on one
CPU-only allocation, so GPU nodes stay free for pipeline runs.

#### Reproducing the list-07 batches

The ordered inputs are
[`full_pipeline_pxds_07_batch01.txt`](assets/pxd_lists/full_pipeline_pxds_07_batch01.txt)
and [`full_pipeline_pxds_07_batch02.txt`](assets/pxd_lists/full_pipeline_pxds_07_batch02.txt):
the first and second 100 entries of `Trackers/full_pipeline_pxds_07.csv`.
These runs omit `--max-raw-files`, so completion requires every selected RAW
file, not a capped subset.

Initialize the pinned dependencies with `git submodule update --init --recursive`
and follow the setup instructions above for environments, model, and taxonomy.
The Globus prefetch submission example is
[`prefetch_batch07_02_globus.slurm`](slurm/prefetch_batch07_02_globus.slurm)
(10 CPUs, 64 GB, 48 hours). It uses the PRIDE public collection and PSU ICDS
destination. Before reusing it, change the checkout, conda, scratch, Slurm
account/partition, log paths, and destination collection for your installation.
Create the Slurm log directory before calling `sbatch`. Authenticate with an
identity accepted by your destination; for PSU, use `globus session update psu.edu`.
The script checks collection access and uses unbuffered Python output and a
job-specific summary filename. Resume by submitting it again with the same
destination; valid converted files are reused.

For each completed PXD, use the full-pipeline example below with that batch's
destination as `CENTRAL_MZML_DIR`, a unique run directory, and `--mode full`.
The recent list-07 full runs allocate 10 CPUs, one GPU, 128 GB, and 48 hours.
For initially incomplete inventories, pass
`-c "$HAMLET/slurm/batch07_01_remaining_fetch.config"` to Nextflow to allow
24 hours for fetching and terminate on fetch failure. That configuration is
[included here](slurm/batch07_01_remaining_fetch.config).
Local credentials, installed environments, reference data, caches, downloaded
spectra, and generated results are not supplied by these batch lists or scripts.

### Step 2: Run the full pipeline against the prefetched data

Once a PXD's download is complete (its `<dest-dir>/<PXD>/fetch_inventory.json`
has `"complete": true`), launch the full pipeline against it, passing the same
directory as `--central_mzml_dir` so `fetch_pxd` sees the files as already
fetched and skips re-downloading/re-converting entirely.

**Full example: slurm job to run the full pipeline against prefetched mzML**
(`slurm/PXD067317_prefetched.slurm` — one such job was generated per PXD in the
`prefetch_test100` batch, by substituting the PXD into this template):
```bash
#!/bin/bash
#SBATCH --job-name=PXD067317_prefetched
#SBATCH --partition=standard
#SBATCH --account=ncems_cr_default
#SBATCH --nodes=1
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=10
#SBATCH --mem=64G
#SBATCH --time=48:00:00
#SBATCH --output=HAMLETruns/PXD067317_prefetched/slurm_%j.log

set -euo pipefail

HAMLET=/path/to/HAMLET
RUN_DIR="$HAMLET/HAMLETruns/PXD067317_prefetched"
PXD=PXD067317
TAXONOMY_DIR="$HAMLET/assets/taxonomy"
CASCADIA_MODEL="$HAMLET/assets/cascadia.ckpt"
# Same --dest-dir used in Step 1: fetch_pxd finds the mzML/fetch_inventory.json
# already there and skips re-downloading/re-converting.
CENTRAL_MZML_DIR=/scratch/ims86/prefetch_test100

mkdir -p "$RUN_DIR"
cd "$RUN_DIR"

source /path/to/miniconda3/etc/profile.d/conda.sh
conda activate meti_env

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
```

Generate one of these per PXD with a simple substitution and submit them all:

```bash
for p in PXD000475 PXD002501 PXD003789; do   # any PXDs already prefetched into $CENTRAL_MZML_DIR
  sed "s/PXD067317/${p}/g" slurm/PXD067317_prefetched.slurm > "slurm/${p}_prefetched.slurm"
  sbatch "slurm/${p}_prefetched.slurm"
done
```

Each job writes its final report to
`HAMLETruns/<PXD>_prefetched/results/<PXD>/<PXD>_aggregated_results.json`
(the aggregation step still fetches/validates spectra as a safety check, but
finds them already present and skips straight to processing).

### Other invocation patterns and partial modes

Running `nextflow run main.nf --pxd <PXD>` directly (without prefetching) still
works and is useful for one-off quick tests — see
[docs/README.md](docs/README.md) for direct single-PXD runs, CSV-batch runs,
Globus transfer, and the pre-configured CI/CD test datasets. `--mode` also
accepts several partial pipeline modes besides `full` (see the `--mode` entry
in [Parameters](#parameters) below for a summary, and
[docs/README.md](docs/README.md) for full invocation examples, including the
`--update_from_existing` reprocessing workflow).

### Manifest-driven stage control

HAMLET now uses `results/pipeline_stage_manifest.json` as the single source of truth for per-PXD stage execution.

- `--mode` selects which stages are eligible to run; partial modes always stop at aggregation.
- On each run, HAMLET reconciles the manifest from existing outputs.
- RunAssessor runs inside the combined fetch task; its separate `run_assessor` manifest record still supports independent reruns on cached spectra.
- Per stage, each PXD has:
  - `availability`: whether the stage is allowed to run
  - `complete`: computed from checkpoint files
  - `key_outputs`: checkpoint file patterns used to determine completion

### RunAssessor within MassSpecOrganismID

MassSpecOrganismID uses the `runassessor==0.9.1` package in `meti_env`, invoked
with `python -m runassessor.runassessor`. The environment manifest pins this
version; to upgrade an existing environment:

```bash
conda run -n meti_env python -m pip install runassessor==0.9.1
```

The retained legacy `run_assessor` process and its script override are not used
by the v3.0.1 workflow.

Organism identification has a 12-hour Nextflow process limit. Future Slurm
submissions request 48 hours for the entire job, including fetching and
aggregation, not just organism identification. Changes apply to newly launched
Nextflow runs, not processes already running.

---

### Standalone SDRF generation

After the pipeline produces `*_aggregated_results.json` outputs, you can generate SDRF-Proteomics v1.1.0 TSV files independently using the agentic metadata script.

**Run the agentic extraction + SDRF conversion for one PXD:**

```bash
python src/python/run_agentic_metadata.py \
  --input results/PXDxxxxxx/PXDxxxxxx_aggregated_results.json \
  --outdir store/agentic_results_files/PXDxxxxxx/ \
  --pride_cache pride_survey/pride_cache \
  --pmc_cache pride_survey/pmc_cache
```

Output: `store/agentic_results_files/PXDxxxxxx/sdrf.tsv`

**Batch run with parallelism (requires GNU parallel):**

```bash
parallel -j 10 < run_agentic_metadata.cmds
```

---

### PRIDE survey (`src/python/pride_survey.py`)

`pride_survey.py` is a standalone utility for surveying all public PRIDE projects, building a master dataset, and slicing it into analysis subsets. It runs in three explicit stages that can be invoked independently or combined.

### Stages

| Flag | Stage | Description |
|------|-------|-------------|
| `--update_caches` | 1 — Update caches | Fetches all PRIDE projects (paginated) and PMC full-text for each project that has a PubMed ID. Results are stored in `<outdir>/pride_cache` and `<outdir>/pmc_cache`. Already-cached entries are skipped. |
| `--build_master` | 2 — Build master.csv | Reads the caches and produces `master.csv` with one row per PRIDE project, including organism names, taxids, raw file count, experiment types, publication license, and reannotation status flags. |
| `--parse_subsets` | 3 — Parse subsets | Reads master.csv, writes analysis subset CSVs (e.g. LiP-MS projects), and runs LLM analysis on each subset using `<outdir>/llm_cache`. |

### Arguments

| Argument | Default | Description |
|----------|---------|-------------|
| `--update_caches` | off | Run Stage 1: fetch/refresh PRIDE and PMC caches |
| `--build_master` | off | Run Stage 2: build master.csv from caches |
| `--parse_subsets` | off | Run Stage 3: parse subsets and run LLM analysis |
| `--outdir` | `./pride_survey/` | Directory containing `pride_cache`, `pmc_cache`, `llm_cache`, and subset CSVs |
| `--master` | `./master.csv` | Path to write (Stage 2) or read (Stage 3) master.csv |
| `--prompt` | `assets/prompts/minimal_lipms.txt` | LLM prompt file used in Stage 3 |

### Columns in master.csv

| Column | Source | Description |
|--------|--------|-------------|
| `accession` | PRIDE | PXD accession |
| `pubmed_id` | PRIDE references | PubMed ID of the associated publication |
| `pmc_id` | PMC cache | PMC ID resolved from the PubMed ID |
| `raw_file_count` | PRIDE files | Number of `.raw` files in the project |
| `organism` | PRIDE organisms | Semicolon-separated organism names |
| `taxids` | PRIDE organisms | Semicolon-separated NCBI taxids (from `NEWT:XXXXX` accession codes) |
| `experiment_types` | PRIDE experimentTypes | Semicolon-separated experiment type names |
| `pub_license` | PMC full-text response | Open-access license (e.g. `CC BY`, `CC BY-NC-ND`) |
| `Reannotated` | — | Boolean flag for tracking reannotation status |
| `Reannotation_QC` | — | Boolean flag for tracking QC status |

### Usage examples

**Stage 1 only — refresh caches:**
```bash
python src/python/pride_survey.py --update_caches --outdir pride_survey/
```

**Stage 2 only — build master.csv from existing caches:**
```bash
python src/python/pride_survey.py \
  --build_master \
  --outdir pride_survey/ \
  --master master.csv
```

**All stages in one run:**
```bash
python src/python/pride_survey.py \
  --update_caches \
  --build_master \
  --parse_subsets \
  --outdir pride_survey/ \
  --master master.csv \
  --prompt assets/prompts/minimal_lipms.txt
```

**Using a separate output directory (e.g. for a dated survey run):**
```bash
python src/python/pride_survey.py \
  --build_master \
  --outdir pride_survey_06022026/ \
  --master pride_survey_06022026/master.csv
```

> **Note:** `pride_cache` (~hundreds of MB) and `pmc_cache` (~2.5 GB) are large binary JSON files stored in `--outdir`. Stage 1 is incremental — running `--update_caches` again will only fetch projects not already in `pmc_cache`.

---

### Parameters

### Input

| Parameter | Default | Description |
|-----------|---------|-------------|
| `--pxd` | — | Single PRIDE accession (mutually exclusive with `--pxd_csv`) |
| `--pxd_csv` | — | CSV file with a `PXD` column |
| `--num_pxds` | all | Limit how many PXDs to read from `--pxd_csv` |

### Download & conversion

| Parameter | Default | Description |
|-----------|---------|-------------|
| `--max_raw_files` | `30` | Max RAW files per PXD (`null` = all) |
| `--globus` | `false` | Transfer PRIDE RAW files using Globus instead of aria2c/wget |
| `--globus_source_collection` | EMBL-EBI Public Data | Source Globus collection UUID |
| `--globus_destination_collection` | local collection | Destination UUID; discovered with `globus endpoint local-id` when unset |
| `--globus_destination_base` | `central_mzml_dir` | Destination collection path corresponding to central storage |
| `--use_aria2c` | `true` | Parallel downloads via aria2c |
| `--use_wget` | `false` | Explicitly use wget for RAW downloads instead of aria2c. Cannot be combined with `--globus`. |
| `--aria2c_threads` | `16` | aria2c concurrency per download |
| `--download_timeout` | `4h` | Timeout for download + mzML conversion |
| `--max_parallel_pxds` | `10` | Max PXDs fetched at the same time |

### Output

| Parameter | Default | Description |
|-----------|---------|-------------|
| `--outdir` | `results` | Published results directory |
| `--central_mzml_dir` | `spectral_files` | Central store for converted mzML files |

### Acquisition routing

| Parameter | Default | Description |
|-----------|---------|-------------|
| `--acquisition_type` | `AUTO` | `AUTO`, `DDA`, or `DIA` |
| `--auto_detect` | `true` | Use runAssessor to detect acquisition type and labeling |

### Search

| Parameter | Default | Description |
|-----------|---------|-------------|
| `--taxid` | `9606` | Fallback taxid if no organism evidence is available; override for nonhuman datasets |
| `--sage_config` | `assets/default_sage.config` | SAGE search configuration |
| `--search_min_ptm_psms` | `50` | Min PSMs for a PTM to be included |
| `--search_max_variable_mods` | `3` | Max variable-mod residue types per search |
| `--high_confidence_q_threshold` | `0.01` | spectrum_q threshold for high-confidence PSMs |
| `--min_high_confidence_peptides` | `10` | Min high-confidence PSMs before running PTM-Shepherd |

### Organism identification

| Parameter | Default | Description |
|-----------|---------|-------------|
| `--denovo_threshold` | `70` | Min Casanovo/Cascadia peptide confidence |
| `--min_peptides_for_peptonizer` | `5` | Min peptides required to run Peptonizer2000 |
| `--contaminants_fasta` | `assets/UniversalContaminats.fasta` | Contaminant sequences |
| `--taxid_blocks_file` | `assets/taxid_lists/AllPRIDEtaxids.csv` | Taxid-block definitions used by taxid selection |
| `--organism_id_all` | `false` | Run organism identification on all files even when one representative file would suffice |
| `--num_gpus` | `2` | Number of GPUs for de novo sequencing (controls `maxForks` + `CUDA_VISIBLE_DEVICES` assignment; set to `0` or `1` for single-GPU systems) |

### Metadata extraction

| Parameter | Default | Description |
|-----------|---------|-------------|
| `--run_llm_extraction` | `false` | LLM-based metadata extraction from publications |
| `--n_judge_runs` | `3` | Number of LLM judge runs for consensus |
| `--stage_manifest` | `results/pipeline_stage_manifest.json` | Per-PXD stage availability/completion manifest |
| `--pride_database_path` | `/THISPATHDOESNOTEXIST` | Path to local PRIDE publication text database |
| `--llm_prompt_file` | `src/BaselinePrompt.txt` | Prompt template for LLM extraction |
| `--llm_workers` | `1` | Parallel LLM API calls per PXD |

### runAssessor stage

| Parameter | Default | Description |
|-----------|---------|-------------|
| `--mode` | `full` | `full` (recommended — see [Running HAMLET](#2-running-hamlet)) runs fetch/assessment, organism ID, search, aggregation, and the agentic/judge/SDRF stages. Partial modes stop after writing the aggregated-results JSON: `runassessor only` (fetch + assessment only), `organism only` (+ organism identification), `search only` (+ taxid selection and database search). `agentic only` skips fetch/organism ID/search entirely and reuses a stored aggregate (via `--aggregated_results_dir`) to run agentic extraction, judging, and SDRF finalization. Quote names containing spaces. Full worked examples for each partial mode, plus the `--update_from_existing` reprocessing workflow, are in [docs/README.md](docs/README.md#pipeline-modes-and-updating-existing-results). |
| `--runassessor_submodule_dir` | `submodules/runassessor` | Retained legacy process setting; active fetch uses the installed RunAssessor package |
| `--organism_id_submodule_dir` | `submodules/MassSpecOrganismID` | Standalone fetch and organism-ID source |

### Tool paths

| Parameter | Default | Description |
|-----------|---------|-------------|
| `--conda_base` | `/storage/group/epo2/default/ims86/miniconda3` | ROAR default; pass your actual Conda installation prefix elsewhere |
| `--cascadia_model_path` | `assets/cascadia.ckpt` | Cascadia DIA model checkpoint |
| `--peptonizer2000_host_path` | `submodules/MassSpecOrganismID/submodules/peptonizer2000` | Patched nested Peptonizer2000 workflow source |

---

## 3. Store and Per-PXD Contents

### Runtime output layout

Converted spectra have one canonical location under `--central_mzml_dir` (default: `spectral_files`). A downloaded RAW file is deleted only after its same-stem mzML file passes validation. The full pipeline and `--mode 'runassessor only'` both use this same storage policy.

```text
spectral_files/
└── PXDxxxxxx/
  ├── run-01.mzML                         # Canonical spectrum file
  ├── PXDxxxxxx_PRIDEmetadata.json
  ├── pmc_json/
  └── runAssessor/
    └── study_metadata.json
```

Spectral directories are not copied into `--outdir`. Each processed PXD publishes derived results only:

```
results/
└── PXDxxxxxx/
    ├── organism_results/                    # Casanovo + Peptonizer2000 outputs
    ├── search/                              # SAGE or DIA-NN search results
    ├── llm_results/                         # LLM-extracted metadata (if enabled)
    ├── agentic_metadata/                    # Agentic enrichment outputs (if enabled)
    ├── taxid_mapping.json
    ├── taxid_warnings.json
    └── PXDxxxxxx_aggregated_results.json    # ← main output
```

The `*_aggregated_results.json` is the primary deliverable: a single document with runAssessor data, organism identification, search results, PTM fractions, PRIDE metadata, and optionally LLM/agentic enrichments.

### Agentic metadata, judge, and SDRF flow

The final SDRF is generated from the per-PXD runtime outputs under `results/`; `store/` is an archival layout and is not an input to this workflow. The builder combines the aggregated results JSON with all three integrated agent JSONs. It does not use a raw agent response directly.

```mermaid
flowchart TD
  A["PRIDE RAW files"] --> B["<b>fetch_pxd</b>"]
  B --> C["spectral_files/PXD/run-*.mzML"]
  C --> D["<b>RunAssessor inside fetch_pxd</b>"]
  D --> E["runAssessor metadata"]
  E --> F["<b>aggregate_results</b>"]
  F --> G["results/PXD/PXD_aggregated_results.json"]

  H["PRIDE cache + PMC publication text"] --> I["<b>agentic_metadata_extraction</b>"]
  G --> I
  U["Stored full aggregate<br/>agentic-only mode"] --> I
  I --> J["TechnicalAgent integrated JSON"]
  I --> K["BiologicalAgent integrated JSON"]
  I --> L["ExperimentalDesignAgent integrated JSON"]

  J --> M["<b>llm_judge</b>: N independent passes"]
  K --> M
  L --> M
  H --> M
  M --> N["majority-vote refinement consensus"]
  N --> O["llm_refinement_judge/json_outputs/PXD_sdrf_overrides.json"]

  G --> P["<b>finalize_sdrf</b>"]
  J --> P
  K --> P
  L --> P
  O --> P
  P --> R["sdrf_builder.py:<br/>AgenticToSDRF"]
  R --> Q["results/PXD/agentic_metadata/PXD.sdrf.tsv"]
  Q --> S["<b>sdrf_judge</b>: final SDRF evaluation"]
  H --> S
  S --> T["results/PXD/sdrf_judge/"]
```

By default, **`llm_judge`** makes three independent evaluations (`--n_judge_runs 3`) against publication text and the integrated agent values. It majority-votes each field/value evaluation and writes the refinement consensus to `llm_refinement_judge/json_outputs/<PXD>_sdrf_overrides.json`.

**`finalize_sdrf`** reads that override document, accepts only an unambiguous selected value from the safe-field allowlist, and passes the resulting `{builder_field: value}` dictionary to `AgenticToSDRF`. The override applies in memory during TSV construction; it never mutates the three integrated JSONs. Each override artifact also retains judge verdict, correctness/completeness, hallucination/type-mismatch flags, and any corrected value for future provenance or confidence reporting.

The current safe override fields are organism/sample attributes, instrument, label, replicate and fraction identifiers, and experimental factor value. Technical fields derived directly from runAssessor or search output, including acquisition method, dissociation, mass tolerance, and modification parameters, are not currently judge-overridable. After rendering, **`sdrf_judge`** evaluates the exact final SDRF and writes the authoritative final metrics and annotation review under `sdrf_judge/`.

---

### Store coverage as of 2026-08-18

The three primary directories under [`store/`](store/) are packaged pipeline outputs. Full file layouts, stage coverage, and the JSON schema reference are in [`store/README.md`](store/README.md).

| Directory | PXD count | Contents |
|---|---:|---|
| [`store/aggregated_results_files/`](store/aggregated_results_files/) | 2,756 | One aggregated pipeline-results JSON per PXD |
| [`store/agentic_results_files/`](store/agentic_results_files/) | 1,820 | Per-PXD BiologicalAgent, ExperimentalDesignAgent, and TechnicalAgent outputs |
| [`store/hamlet_sdrfs/`](store/hamlet_sdrfs/) | 306 | Curated SDRF-Proteomics TSV files |

### `store/aggregated_results_files/` version summary

| Category | Count | Meaning |
|---|---:|---|
| Full pipeline (`run_mode: full`) | **2,647** | Fetch, runAssessor, organism identification, search, aggregation, and PRIDE metadata completed |
| Agentic-only (`run_mode: agentic_only`) | **109** | Single-commit agentic-only records; no richer full-pipeline record exists in git history |
| Historical downgrades restored | **9** | Included in the 2,647 full-pipeline records above after restoration from git history |

The restored PXDs are `PXD002080`, `PXD003209`, `PXD004143`, `PXD005463`, `PXD009602`, `PXD012307`, `PXD012986`, `PXD014528`, and `PXD021874`. The richest recovered records were `PXD003209`, `PXD004143`, and `PXD005463`; they retain PTM open-search and modification-site-fraction results, and the first two also retain LLM metadata.

---

## 4. Further Documentation

Start with [store/README.md](store/README.md) for the complete store schema, version/run-mode distinctions, and coverage tables. The following documents cover the most common operating and development paths:

| Topic | Documentation |
|---|---|
| Legacy usage patterns (single-PXD, CSV batch, Globus, partial modes) | [docs/README.md](docs/README.md) |
| Agentic-only execution | [docs/AGENTIC_ONLY_WORKFLOW.md](docs/AGENTIC_ONLY_WORKFLOW.md), [docs/RUNNING_SINGLE_PXD_AGENTIC.md](docs/RUNNING_SINGLE_PXD_AGENTIC.md) |
| Store schema and output validation | [store/README.md](store/README.md), [docs/guides/AGGREGATED_RESULTS_SCHEMA.md](docs/guides/AGGREGATED_RESULTS_SCHEMA.md), [docs/guides/PIPELINE_VERIFICATION.md](docs/guides/PIPELINE_VERIFICATION.md) |
| Pipeline architecture | [docs/architecture/IMPLEMENTATION_NOTES.md](docs/architecture/IMPLEMENTATION_NOTES.md), [docs/architecture/TAXID_DETERMINATION.md](docs/architecture/TAXID_DETERMINATION.md), [docs/ARCHITECTURE_PER_FILE_CLOSED_SEARCH.md](docs/ARCHITECTURE_PER_FILE_CLOSED_SEARCH.md) |
| Storage and operations | [docs/CENTRALIZED_MZML_STORAGE_PLAN.md](docs/CENTRALIZED_MZML_STORAGE_PLAN.md), [docs/guides/PARALLEL_EXECUTION.md](docs/guides/PARALLEL_EXECUTION.md), [docs/guides/AUTO_DETECTION_FEATURE.md](docs/guides/AUTO_DETECTION_FEATURE.md) |
| SDRF roadmap | [docs/SDRF_PLAN.md](docs/SDRF_PLAN.md), [docs/plans/LLM_JUDGE_SDRF_INTEGRATION_PLAN.md](docs/plans/LLM_JUDGE_SDRF_INTEGRATION_PLAN.md) |

### Caching and resume

`resume = true` is set globally in [nextflow.config](nextflow.config). Nextflow caches completed tasks in `work/` — keep this directory to avoid re-running expensive steps. You can also pass `-resume` explicitly on the command line.

---

### Repository structure

```
main.nf                      # Pipeline entrypoint; five --mode choices
nextflow.config              # All parameters and process resources
master.csv                   # Full PRIDE survey master dataset
subset.csv                   # Analysis subset of master.csv
src/
  setup.sh                   # Environment bootstrap
  BaselinePrompt.txt         # LLM prompt template for baseline metadata extraction
  conda_envs/                # Environment YAML definitions
  casanovoBolt/              # Retained legacy source; not executed in v3.0.1
  cascadiaBolt/              # Retained legacy source; not executed in v3.0.1
  python/
    OrganismID.py            # Retained legacy orchestrator; not used by v3.0.1
    run_agentic_metadata.py  # Standalone agentic extraction + SDRF script
    sdrf_builder.py          # AgenticToSDRF class (SDRF-Proteomics v1.1.0)
    conflictAssessment.py    # SDRF field-level conflict assessment vs PRIDE/user SDRFs
    pride_survey.py          # PRIDE Archive survey and master.csv builder
  agentic-metadata/          # Multi-agent metadata extraction system
  analysis/
    plot_style.py            # Shared matplotlib style helpers for figures
    Figure1/  Figure3/  Figure4/
  bash/
    EXAMPLE.sh               # Annotated pipeline invocation examples
    run_single_pxd_test.sh   # Single-PXD test harness
    download_ncbi_taxonomy.sh
    install_search_tools.sh
  command_lists/             # Batch command files for parallel execution
    conflict_assessment.cmds # conflictAssessment.py batch run over gold-standard PXDs
    run_agentic_metadata.cmds
assets/
  cascadia.ckpt              # Cascadia model (download separately)
  default_sage.config        # Default SAGE search parameters
  UniversalContaminats.fasta # Contaminant sequences
  taxid_lists/               # Allowed organism taxid lists
  pxd_lists/                 # PXD accession lists (batch inputs, test sets, tracking)
  nextflow_configs/          # Site-specific Nextflow config overrides (JS2, CyVerse)
  gold_standard_sdrfs/       # Curated reference SDRFs for conflict assessment
  pxd_test_files/            # Test PXD sets for CI/CD validation
docs/
  PLOT_STYLE_GUIDE.md        # Figure style conventions
  architecture/              # Architecture diagrams and design notes
  guides/                    # How-to guides for pipeline operation
store/                       # Aggregated results, SDRFs, and agentic outputs (see store/README.md)
submodules/MassSpecOrganismID/ # Active fetch, organism ID and Peptonizer
Trackers/ResultsTracker.csv  # Populated-section snapshot for 10,214 PXDs in HAMLETruns
slurm/v3.0.1/                # Tracker-derived jobs, dependency manifest and submission helper
```

---

### Troubleshooting

**`command not found: conda`** — Run `source ~/.bashrc` (or `source ~/miniconda3/etc/profile.d/conda.sh`) then retry.

**GPU not utilized / wrong GPU assigned** — The local Nextflow executor does not support the `accelerator` directive. GPU assignment is done via `CUDA_VISIBLE_DEVICES` inside each `organism_id` task using `--num_gpus` (default `2`). If you have a different number of GPUs, override with `--num_gpus <N>` on the command line.

**`ThermoRawFileParser not found`** — Verify the executable exists in `meti_env`
and that `--conda_base`/`--meti_env_path` point at the installation created by setup.

**Exit code 42 on `fetch_pxd`** — The PXD contains no usable RAW files (e.g. DIA-NN output only). This is expected and the PXD is skipped automatically.

**Out of memory during search** — Reduce input files/search complexity or request
more memory within the scheduler allocation. Reducing the memory request does
not reduce a search engine's actual memory use. For example, on a sufficiently
large allocation, override the `search` process in a separate config:
```groovy
withName: search {
    memory = '50 GB'
}
```

**Organism identification times out** — The default normal-run configuration can
ignore this stage's failure; update mode terminates instead. Site profiles can
override error handling. The tracker-based v3.0.1 job config terminates failed
stages and its postcheck rejects missing required results. Inspect the task log;
a successful pipeline exit alone is not proof every result section is populated.

**`parallel: command not found`** — Install GNU parallel: `sudo apt install parallel` or `conda install -c conda-forge parallel`.

---

### License

MIT License — see [LICENSE](LICENSE).
