#!/usr/bin/env python3
"""Update Trackers/ResultsTracker.csv from reports/aggregated_results_reassessment.json.

For each PXD, picks the "most complete" aggregated_results.json among all paths
discovered by reassess_aggregated_results.py and writes it as final_aggregated_results,
updating the 4 boolean columns to match. Rules (per user approval):
  - is_agentic_metadata_copy paths are excluded from candidate selection.
  - Live (non-tar) paths are always preferred over tar-only paths, since batch tar
    extraction can occasionally mis-attribute content between members with identical
    size (observed directly: duplicate 34381-byte PXD000377 tar copies disagreeing on
    modification_site_fractions). Tar-only paths are only used as a last resort.
  - Rows with zero valid (exists + parseable key_areas) candidates are left untouched.
  - Existing notes text is never modified; only a short bracketed tag is appended when
    the selected path is tar-only or differs from the previously recorded path.

Output: Trackers/ResultsTracker_updated.csv (review before replacing the original).
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
REASSESSMENT_PATH = REPO_ROOT / "reports" / "aggregated_results_reassessment.json"
TRACKER_PATH = REPO_ROOT / "Trackers" / "ResultsTracker.csv"
OUTPUT_PATH = REPO_ROOT / "Trackers" / "ResultsTracker_updated.csv"


def source_priority(source: str) -> int:
    if source == "ResultsTracker":
        return 0
    if source == "HAMLETruns":
        return 1
    if source.startswith("store_versioned"):
        return 2
    if source == "store_flat":
        return 3
    if source == "store_other":
        return 4
    if source.startswith("FileList"):
        return 5
    return 6


def candidate_score(p: dict) -> tuple:
    num_true = sum(1 for v in p["key_areas"].values() if v)
    return (
        0 if p["in_tar"] else 1,  # live paths always win over tar-only paths
        num_true,
        -source_priority(p["source"]),
        p.get("size_bytes") or 0,
    )


def main():
    with REASSESSMENT_PATH.open() as f:
        reassessment = json.load(f)

    with TRACKER_PATH.open(newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames
        rows = list(reader)

    stats = {"updated": 0, "path_changed": 0, "tar_only": 0, "untouched_no_candidate": 0, "unchanged": 0}

    for row in rows:
        pxd = row["PXD"]
        rec = reassessment.get(pxd)
        if not rec:
            stats["untouched_no_candidate"] += 1
            continue

        candidates = [
            p for p in rec["paths"]
            if p["exists"] and not p["is_agentic_metadata_copy"] and p.get("key_areas") is not None
        ]
        if not candidates:
            stats["untouched_no_candidate"] += 1
            continue

        best = max(candidates, key=candidate_score)
        key_areas = best["key_areas"]

        new_final_path = best["path"]
        old_final_path = row.get("final_aggregated_results", "").strip()

        tags = []
        if best["in_tar"]:
            tags.append(f"[tar-only: {best['tar_name']}]")
            stats["tar_only"] += 1
        if old_final_path and old_final_path != new_final_path:
            tags.append("[path changed]")
            stats["path_changed"] += 1

        row["runAssessor"] = str(key_areas["runAssessor"])
        row["organism_identification.results"] = str(key_areas["organism_identification.results"])
        row["open_search"] = str(key_areas["Search_and_modification_results"])
        row["modification_site_fractions"] = str(key_areas["modification_site_fractions"])
        row["final_aggregated_results"] = new_final_path

        if tags:
            existing_notes = row.get("notes", "").strip()
            row["notes"] = f"{existing_notes}; {' '.join(tags)}" if existing_notes else " ".join(tags)
            stats["updated"] += 1
        elif old_final_path != new_final_path:
            stats["updated"] += 1
        else:
            stats["unchanged"] += 1

    with OUTPUT_PATH.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Wrote {len(rows)} rows to {OUTPUT_PATH}")
    print(stats)


if __name__ == "__main__":
    main()
