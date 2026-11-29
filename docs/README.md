# HAMLET — Legacy Usage Reference

As of v3.0.1, the primary documented way to run HAMLET is **prefetch, then run
the full pipeline against the prefetched data** — see
[README.md § Running HAMLET](../README.md#2-running-hamlet). This document
preserves the previously-documented invocation patterns (direct single-PXD runs,
CSV batches, Globus transfer, pre-configured test sets, and the partial
`--mode` / `--update_from_existing` workflows) for reference. These still work,
but are no longer the recommended default path.

### Single PXD

```bash
nextflow run main.nf --pxd PXD000070
```

### Single PXD — limit files (for quick testing)

```bash
nextflow run main.nf \
  --pxd PXD000070 \
  --max_raw_files 3 \
  -resume
```

### Globus download and runAssessor-only mode

Use `--globus` to transfer selected PRIDE RAW files from the EMBL-EBI Public Data collection. The Globus CLI must be authenticated, and Globus Connect Personal must expose `--central_mzml_dir` on the destination host.

Use `--mode 'runassessor only'` to run combined `fetch_pxd`/RunAssessor and write
the PXD's aggregated-results JSON, then stop. No organism identification,
database search, or agentic processes are launched.

```bash
nextflow run main.nf \
  -c assets/nextflow_configs/nextflow_JS2.config \
  --pxd PXD000070 \
  --globus \
  --mode 'runassessor only' \
  --max_raw_files 1 \
  -resume
```

### Batch from CSV

The CSV must have a `PXD` column:
```csv
PXD
PXD000070
PXD000312
PXD000534
```

```bash
nextflow run main.nf \
  --pxd_csv master.csv \
  --num_pxds 10 \
  --max_raw_files 5 \
  -resume
```

### Using pre-configured test datasets

Test PXD lists are available in [assets/pxd_test_files/](../assets/pxd_test_files/) for validation and CI/CD:

| Dataset | Count | Purpose |
|---------|-------|---------|
| `ConsolidatedTestPXDs.csv` | 142 | Comprehensive test — all validated test PXDs |
| `GoldStandardSDRFs.csv` | 101 | Production validation — datasets with known-good SDRFs |
| `PXDsTest.csv` | 2 | Quick smoke test for CI/CD pipelines |
| `PXDsingle.csv` | 1 | Single-PXD debugging |

**Quick test with 2 PXDs (fast validation):**
```bash
nextflow run main.nf \
  --pxd_csv assets/pxd_test_files/PXDsTest.csv \
  --max_raw_files 3 \
  -resume
```

**Comprehensive test with 20 datasets:**
```bash
nextflow run main.nf \
  --pxd_csv assets/pxd_test_files/ConsolidatedTestPXDs.csv \
  --num_pxds 20 \
  --max_raw_files 5 \
  -resume
```

See [assets/pxd_test_files/README.md](../assets/pxd_test_files/README.md) for detailed information about each test set.

### Pipeline modes and updating existing results

Select one mode with `--mode` (default: `full`). Quote names containing spaces;
equivalent underscore or hyphen spellings are also accepted.

| Mode | Work performed | Stops after |
|------|----------------|-------------|
| `full` | Fetch/assessment, organism ID, search, aggregation, agentic/judge/SDRF | SDRF finalization |
| `runassessor only` | Fetch/assessment and aggregation | Aggregated-results JSON |
| `organism only` | Fetch/assessment, acquisition detection, organism ID, aggregation | Aggregated-results JSON |
| `search only` | Fetch/assessment, acquisition detection, taxid selection, search, aggregation | Aggregated-results JSON |
| `agentic only` | Reuse stored aggregates; run agentic extraction, judge, SDRF | SDRF finalization |

The old `--agentic_only`, `--runAssessorOnly`, `--run_organism_id`,
`--run_search`, and `--run_agentic_metadata` flags have been removed; supplying
them fails with a migration message. Regenerate previously generated job scripts.

To refresh one stage while preserving the other aggregate sections:

```bash
nextflow run main.nf --pxd PXD000070 --mode 'search only' \
  --num_gpus 0 \
  --update_from_existing true \
  --existing_results_dir /path/to/prior/results \
  --outdir /path/to/new/results
```

Update mode uses
`<existing_results_dir>/<PXD>/<PXD>_aggregated_results.json` as its base.
Organism-only replaces organism identification; search-only replaces search/PTM
results, modification-site fractions, and taxid warnings; RunAssessor-only
replaces RunAssessor and PRIDE metadata. Other sections, including custom data
and prior publication metadata, survive even when their source files are gone.
Version, run mode, aggregation timestamp, relevant input paths, and processing
summary are refreshed. Search-only can also recover taxid evidence from the
embedded organism predictions and metadata if original source files are missing.
Full update refreshes all main stages but retains extra fields and existing
LLM-extracted metadata when no replacement is available.

If the base aggregate is absent, HAMLET explicitly reports this and rebuilds
from available stage outputs, including reusable prior stage directories.
Malformed aggregates or mismatched PXD IDs fail rather than silently discarding
data. The prior directory is never overwritten: `--outdir` must differ from
`--existing_results_dir`. Spectra and tools needed for the selected stage are
still required; missing spectra are fetched as usual.

For organism-only or RunAssessor-only updates, use the same directory arguments
with `--mode 'organism only'` or `--mode 'runassessor only'`, respectively.
The partial modes do not require an OpenRouter key unless optional baseline
LLM extraction is explicitly enabled.

Agentic-only uses a **flat directory of stored aggregate files**, not the
per-PXD results-root layout used by `--existing_results_dir`:

```bash
export OPENROUTER_API_KEY="sk-or-..."
nextflow run main.nf --pxd PXD000070 --mode 'agentic only' \
  --aggregated_results_dir /path/to/aggregates \
  --outdir /path/to/new/agentic_results -resume
# Input: /path/to/aggregates/PXD000070_aggregated_results.json
```

Do not combine agentic-only with `--update_from_existing`. It reuses the supplied
aggregate and runs extraction, judging, and SDRF finalization without launching
fetch, RunAssessor, organism ID, or search.

### Example: disable a stage for one PXD in the manifest

```bash
python - <<'PY'
import json
from pathlib import Path

mf = Path('results/pipeline_stage_manifest.json')
data = json.loads(mf.read_text())
data['pxds']['PXD000070']['stages']['llm_judge']['availability'] = False
mf.write_text(json.dumps(data, indent=2))
print('Updated manifest: disabled llm_judge for PXD000070')
PY
```

### Direct single-PXD/CSV invocation with optional LLM extraction

```bash
export OPENROUTER_API_KEY="sk-or-..."

nextflow run main.nf \
  --pxd_csv master.csv \
  --run_llm_extraction true \
  -resume
```

### Default/forced-mode invocation examples

Default behavior for a normal run:

```bash
nextflow run main.nf --pxd_csv master.csv -resume
```

Force acquisition mode or provide fallback taxid:

```bash
nextflow run main.nf \
  --pxd PXD000070 \
  --acquisition_type DDA \
  --taxid 9606 \
  -resume
```
