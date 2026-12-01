# PXDs Needing Higher-Memory `search` Rerun

Context: `nextflow.config`'s `roar_basic` profile caps the `search` process at
`56 GB` to fit inside the current SLURM job allocation (`--mem=64G` on the
`standard` partition). This is lower than the previous `110 GB` value, which
existed to avoid OOM-kills/inactivity-watchdog timeouts on large DIA-NN
(DIA-mode) runs. Large/complex DIA PXDs may need more than 56 GB and should
be rerun with a bumped `--mem` (and a correspondingly raised `search` memory
config, e.g. via a one-off profile override) once identified.

Track any PXD whose `search` stage fails, times out, or shows memory pressure
under the 56 GB cap here, so they can be batched into a higher-memory rerun.

| PXD | Job ID | Symptom | Date noted | Status |
|---|---|---|---|---|
| | | | | |
