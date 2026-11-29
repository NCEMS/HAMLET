"""Regenerate Trackers/full_pipeline_pxds_0*.csv from ResultsTracker_updated.csv.

Selects PXDs with no final_aggregated_results and no notes (i.e. no reason on
record for being incomplete), preserving tracker row order, and splits them
into N roughly-equal chunk files matching the legacy naming convention.
"""
from __future__ import annotations

import csv
import math
from pathlib import Path

TRACKER_PATH = Path("Trackers/ResultsTracker_updated.csv")
OUTPUT_DIR = Path("Trackers")
OUTPUT_PREFIX = "full_pipeline_pxds_0"
NUM_CHUNKS = 8


def main() -> None:
    with TRACKER_PATH.open(newline="") as f:
        rows = list(csv.DictReader(f))

    pending = [
        r["PXD"]
        for r in rows
        if not r["final_aggregated_results"].strip() and not r["notes"].strip()
    ]

    # Remove legacy list files.
    for old in sorted(OUTPUT_DIR.glob(f"{OUTPUT_PREFIX}*.csv")):
        old.unlink()

    chunk_size = math.ceil(len(pending) / NUM_CHUNKS)
    for i in range(NUM_CHUNKS):
        chunk = pending[i * chunk_size : (i + 1) * chunk_size]
        out_path = OUTPUT_DIR / f"{OUTPUT_PREFIX}{i + 1}.csv"
        with out_path.open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["PXD"])
            for pxd in chunk:
                writer.writerow([pxd])
        print(f"Wrote {len(chunk)} PXDs to {out_path}")

    print(f"Total pending PXDs: {len(pending)}")


if __name__ == "__main__":
    main()
