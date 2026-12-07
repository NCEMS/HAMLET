#!/usr/bin/env python
"""
bulk_prefetch_mzml.py

Standalone bulk pre-fetch/convert wrapper, decoupled from the Nextflow pipeline.

Given a list of PXD accessions, this script:
  1. Queries the PRIDE API for each PXD's file manifest.
  2. Selects the .raw files to download (optionally capped per-PXD).
  3. Downloads files using aria2c/wget with configurable concurrency, or
      Globus (--use-globus), whose transfer parallelism is service-managed.
  4. Converts downloaded .raw files to .mzML with separate configurable
      concurrency via ThermoRawFileParser.
  5. Deletes the .raw file as soon as its .mzML has been validated.
  6. Leaves behind <dest_dir>/<PXD>/*.mzML plus a fetch_inventory.json per PXD,
     in the same format FetchPXD.py produces, so the real pipeline can re-use
     the converted PXDs later (via its central mzml cache / spectral_files dir).

This script is intentionally standalone: it does NOT touch stage_manifest.json,
does NOT write pipeline logs, and will not interfere with any currently running
Nextflow jobs. It is meant to be run OUTSIDE of / ahead of the full pipeline,
e.g. to pre-populate a scratch "spectral_files" directory for a batch of PXDs
before launching the full pipeline against them with --spectral_files_dir.

Requires: conda env with aria2c + ThermoRawFileParser on PATH (e.g. meti_env),
and (optionally) a logged-in `globus` CLI if --use-globus is passed.

Usage:
    python bulk_prefetch_mzml.py --pxd-list pxds.txt --dest-dir /scratch/ims86/spectral_files \
        --max-raw-files 25 --download-concurrency 10 --conversion-concurrency 10 --use-aria2c

    python bulk_prefetch_mzml.py --pxd-list pxds.txt --dest-dir /scratch/ims86/spectral_files \
        --use-globus
"""
import argparse
import json
import os
import sys
import shutil
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List, Optional

import requests

# Reuse the exact fetch/convert/validate logic already used by the real pipeline,
# rather than re-implementing it (avoids behavior drift between the two).
_MASSSPEC_SRC = Path(__file__).resolve().parents[2] / "submodules" / "MassSpecOrganismID" / "src"
sys.path.insert(0, str(_MASSSPEC_SRC))

from FetchPXD import (  # noqa: E402
    PRIDE_GLOBUS_COLLECTION,
    fetch_pride_project_and_files,
    load_pride_cache_entries,
    select_raw_file_records,
    write_fetch_inventory,
    mark_fetch_inventory_complete,
    check_existing_mzml_files,
    validate_mzml_file,
    raw_file_stem,
    missing_raw_file_records,
    local_raw_files_by_stem,
    verify_download_size,
    convert_spectral_file_to_mzml,
    remove_converted_raw_files,
    download_ftp_file_aria2c,
    download_ftp_file_wget,
    transfer_files_via_globus,
    GlobusTransferError,
)


def load_pxd_list(path: str) -> List[str]:
    pxds = []
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            pxd = line.strip()
            if pxd and not pxd.startswith("#"):
                pxds.append(pxd)
    return pxds


MAX_SIZE_MISMATCH_RETRIES = 3


def download_and_convert_one(
    file_record: dict,
    pxd_dir: str,
    use_aria2c: bool,
    aria2c_threads: int,
) -> bool:
    """Backward-compatible combined operation using the two independent phases."""
    return (
        download_one(file_record, pxd_dir, use_aria2c, aria2c_threads)
        and convert_one(file_record, pxd_dir)
    )


def download_one(
    file_record: dict,
    pxd_dir: str,
    use_aria2c: bool,
    aria2c_threads: int,
) -> bool:
    """Download and size-check one RAW file without converting it."""
    file_name = file_record["file_name"]
    outfile_path = os.path.join(pxd_dir, file_name)
    try:
        size_reason = None
        for attempt in range(1, MAX_SIZE_MISMATCH_RETRIES + 1):
            if not os.path.exists(outfile_path):
                print(f"[{file_name}] downloading (attempt {attempt}/{MAX_SIZE_MISMATCH_RETRIES})...")
                if use_aria2c:
                    download_ftp_file_aria2c(file_record["ftp_url"], outfile_path, aria2c_threads)
                else:
                    download_ftp_file_wget(file_record["ftp_url"], outfile_path)

            size_valid, size_reason = verify_download_size(
                outfile_path, file_record.get("file_size_bytes")
            )
            if size_valid:
                return True
            print(f"[{file_name}] WARNING: {size_reason} (attempt {attempt}/{MAX_SIZE_MISMATCH_RETRIES})")
            if os.path.exists(outfile_path):
                os.remove(outfile_path)
        print(f"[{file_name}] ERROR: {size_reason}; giving up after {MAX_SIZE_MISMATCH_RETRIES} attempts")
    except Exception as exc:  # noqa: BLE001 - report and continue with other files
        print(f"[{file_name}] ERROR: {exc}")
        traceback.print_exc()
    return False


def convert_one(file_record: dict, pxd_dir: str) -> bool:
    """Convert, validate, and remove one already-downloaded RAW file."""
    file_name = file_record["file_name"]
    raw_path = os.path.join(pxd_dir, file_name)
    try:
        if not os.path.isfile(raw_path):
            print(f"[{file_name}] ERROR: downloaded RAW file is missing")
            return False
        mzml_path = convert_spectral_file_to_mzml(raw_path)
        if not mzml_path or not os.path.exists(mzml_path):
            print(f"[{file_name}] ERROR: conversion failed")
            return False
        is_valid, reason = validate_mzml_file(mzml_path)
        if not is_valid:
            print(f"[{file_name}] ERROR: produced mzML failed validation: {reason}")
            os.remove(mzml_path)
            return False
        os.remove(raw_path)
        print(f"[{file_name}] OK -> {os.path.basename(mzml_path)}")
        return True
    except Exception as exc:  # noqa: BLE001 - report and continue with other files
        print(f"[{file_name}] ERROR: {exc}")
        traceback.print_exc()
        return False


def process_pxd(
    pxd: str,
    dest_dir: str,
    max_raw_files: Optional[int],
    use_aria2c: bool,
    aria2c_threads: int,
    concurrency: int,
    use_globus: bool,
    globus_source_collection: str,
    globus_destination_collection: Optional[str],
    globus_destination_base: Optional[str],
    pride_cache_entries: Optional[dict] = None,
    download_concurrency: int = 10,
) -> dict:
    print(f"\n{'=' * 80}\nProcessing {pxd}\n{'=' * 80}")
    pxd_dir = os.path.join(dest_dir, pxd)
    os.makedirs(pxd_dir, exist_ok=True)

    metadata_file = os.path.join(pxd_dir, f"{pxd}_PRIDEmetadata.json")
    try:
        pride_data = fetch_pride_project_and_files(pxd)
    except (requests.exceptions.RequestException, RuntimeError) as exc:
        if os.path.exists(metadata_file):
            print(f"WARNING: Live PRIDE API call failed for {pxd} ({exc}); falling back to cached {metadata_file}")
            with open(metadata_file, encoding="utf-8") as handle:
                pride_data = json.load(handle)
        elif pride_cache_entries and pxd in pride_cache_entries:
            print(f"WARNING: Live PRIDE API call failed for {pxd} ({exc}); falling back to bulk pride_survey/pride_cache snapshot (no per-PXD cache yet)")
            pride_data = pride_cache_entries[pxd]
        else:
            raise
    files_info = pride_data["files"]

    with open(metadata_file, "w", encoding="utf-8") as handle:
        json.dump(pride_data, handle, indent=2)

    selected_files = select_raw_file_records(files_info, max_raw_files)
    if not selected_files:
        print(f"WARNING: no downloadable .raw files found for {pxd}; skipping")
        return {"pxd": pxd, "selected": 0, "converted": 0, "failed": 0}

    write_fetch_inventory(pxd_dir, pxd, selected_files, max_raw_files)

    # Skip files that already have a valid mzML (e.g. a resumed run).
    _, existing_mzml = check_existing_mzml_files(pxd_dir)
    valid_stems = set()
    for mzml in existing_mzml:
        is_valid, reason = validate_mzml_file(mzml)
        if is_valid:
            valid_stems.add(raw_file_stem(mzml))
        else:
            print(f"  removing corrupt existing mzML: {os.path.basename(mzml)} ({reason})")
            os.remove(mzml)

    missing_files = missing_raw_file_records(selected_files, valid_stems)
    if not missing_files:
        mark_fetch_inventory_complete(pxd_dir)
        removed = remove_converted_raw_files(pxd_dir)
        print(f"✓ {pxd} already fully converted ({len(valid_stems)}/{len(selected_files)} mzML); removed {removed} stray .raw file(s)")
        return {"pxd": pxd, "selected": len(selected_files), "converted": len(valid_stems), "failed": 0}

    retained_raw = local_raw_files_by_stem(pxd_dir)
    files_to_fetch = [
        f for f in missing_files if raw_file_stem(f["file_name"]) not in retained_raw
    ]

    if use_globus and files_to_fetch:
        print(f"Submitting Globus batch transfer for {len(files_to_fetch)} file(s)...")
        transfer_files_via_globus(
            pxd,
            files_to_fetch,
            pxd_dir,
            globus_source_collection,
            globus_destination_collection,
            globus_destination_base or dest_dir,
            skip_source_errors=True,
        )
        # After a successful Globus transfer, files are already on disk; only
        # conversion remains below.

    if not use_globus and files_to_fetch:
        with ThreadPoolExecutor(max_workers=max(1, download_concurrency)) as pool:
            futures = {
                pool.submit(download_one, f, pxd_dir, use_aria2c, aria2c_threads): f
                for f in files_to_fetch
            }
            for future in as_completed(futures):
                future.result()

    skipped_files = [
        f["file_name"] for f in missing_files
        if not os.path.isfile(os.path.join(pxd_dir, f["file_name"]))
    ]
    missing_files = [
        f for f in missing_files
        if os.path.isfile(os.path.join(pxd_dir, f["file_name"]))
    ]

    converted = 0
    failed = 0
    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        futures = {
            pool.submit(convert_one, f, pxd_dir): f
            for f in missing_files
        }
        for future in as_completed(futures):
            if future.result():
                converted += 1
            else:
                failed += 1

    _, final_mzml = check_existing_mzml_files(pxd_dir)
    final_valid_stems = {
        raw_file_stem(m) for m in final_mzml if validate_mzml_file(m)[0]
    }
    expected_stems = {raw_file_stem(f["file_name"]) for f in selected_files}
    final_valid = sum(raw_file_stem(f["file_name"]) in final_valid_stems for f in selected_files)
    if expected_stems <= final_valid_stems:
        mark_fetch_inventory_complete(pxd_dir)
    removed = remove_converted_raw_files(pxd_dir)

    print(
        f"\n{pxd} summary: {final_valid}/{len(selected_files)} valid mzML "
        f"({converted} newly converted, {failed} failed), removed {removed} .raw file(s)"
    )
    return {
        "pxd": pxd,
        "selected": len(selected_files),
        "converted": final_valid,
        "failed": len(selected_files) - final_valid,
        "missing_files": skipped_files,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pxd-list", required=True, help="Text file with one PXD accession per line")
    parser.add_argument("--dest-dir", required=True, help="Destination root; populated as <dest-dir>/<PXD>/*.mzML")
    parser.add_argument("--max-raw-files", type=int, default=None, help="Cap on .raw files downloaded per PXD")
    parser.add_argument("--download-concurrency", type=int, default=10, help="Concurrent aria2c/wget downloads per PXD (default: 10; Globus manages its own transfer parallelism)")
    parser.add_argument("--conversion-concurrency", type=int, default=None, help="Concurrent ThermoRawFileParser conversions per PXD (default: 10)")
    parser.add_argument("--concurrency", type=int, default=None, help="Deprecated alias for --conversion-concurrency")
    parser.add_argument("--use-aria2c", action="store_true", help="Use aria2c instead of wget for downloads (ignored if --use-globus)")
    parser.add_argument("--aria2c-threads", type=int, default=4, help="Connections/segments per aria2c download")
    parser.add_argument("--use-globus", action="store_true", help="Use Globus transfer instead of aria2c/wget")
    parser.add_argument("--globus-source-collection", default=PRIDE_GLOBUS_COLLECTION, help="Globus source collection UUID (default: PRIDE archive)")
    parser.add_argument("--globus-destination-collection", default=None, help="Globus destination collection UUID (default: local endpoint)")
    parser.add_argument("--globus-destination-base", default=None, help="Globus destination base path (default: --dest-dir)")
    parser.add_argument("--summary-json", default=None, help="Optional path to write a JSON summary of results")
    parser.add_argument("--pride-cache", default=None, help="Path to a bulk PRIDE projects/all snapshot (e.g. pride_survey/pride_cache) used as a last-resort fallback when the live API fails and no per-PXD metadata cache exists yet")
    args = parser.parse_args()

    conversion_concurrency = args.conversion_concurrency
    if conversion_concurrency is None:
        conversion_concurrency = args.concurrency if args.concurrency is not None else 10
    if args.download_concurrency < 1 or conversion_concurrency < 1:
        parser.error("download and conversion concurrency must both be at least 1")

    if args.use_globus and not shutil.which("globus"):
        print("ERROR: --use-globus was given but the 'globus' CLI is not on PATH", file=sys.stderr)
        sys.exit(1)

    pxds = load_pxd_list(args.pxd_list)
    if not pxds:
        print(f"ERROR: no PXDs found in {args.pxd_list}", file=sys.stderr)
        sys.exit(1)

    os.makedirs(args.dest_dir, exist_ok=True)
    print(f"Processing {len(pxds)} PXD(s) -> {args.dest_dir}")
    print(f"Download method: {'Globus' if args.use_globus else ('aria2c' if args.use_aria2c else 'wget')}")
    print(f"Download concurrency: {'Globus-managed' if args.use_globus else args.download_concurrency}")
    print(f"Conversion concurrency: {conversion_concurrency}")

    pride_cache_entries = None
    if args.pride_cache:
        print(f"Scanning pride_cache snapshot for {len(pxds)} PXD(s): {args.pride_cache}")
        pride_cache_entries = load_pride_cache_entries(args.pride_cache, set(pxds))
        print(f"Found {len(pride_cache_entries)}/{len(pxds)} PXD(s) in pride_cache snapshot")

    results = []
    for pxd in pxds:
        try:
            results.append(
                process_pxd(
                    pxd=pxd,
                    dest_dir=args.dest_dir,
                    max_raw_files=args.max_raw_files,
                    use_aria2c=args.use_aria2c,
                    aria2c_threads=args.aria2c_threads,
                    concurrency=conversion_concurrency,
                    use_globus=args.use_globus,
                    globus_source_collection=args.globus_source_collection,
                    globus_destination_collection=args.globus_destination_collection,
                    globus_destination_base=args.globus_destination_base,
                    pride_cache_entries=pride_cache_entries,
                    download_concurrency=args.download_concurrency,
                )
            )
        except GlobusTransferError as exc:
            print(f"FATAL Globus error processing {pxd}: {exc}", file=sys.stderr, flush=True)
            results.append({"pxd": pxd, "selected": 0, "converted": 0, "failed": -1, "error": str(exc)})
            break
        except Exception as exc:  # noqa: BLE001 - keep going to the next PXD
            print(f"ERROR processing {pxd}: {exc}")
            traceback.print_exc()
            results.append({"pxd": pxd, "selected": 0, "converted": 0, "failed": -1, "error": str(exc)})

    print(f"\n{'=' * 80}\nFINAL SUMMARY\n{'=' * 80}")
    for r in results:
        print(f"  {r['pxd']}: {r['converted']}/{r['selected']} converted, {r['failed']} failed")

    if args.summary_json:
        with open(args.summary_json, "w", encoding="utf-8") as handle:
            json.dump(results, handle, indent=2)
        print(f"\nWrote summary to {args.summary_json}")
    if any(r["failed"] != 0 for r in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
