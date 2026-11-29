#!/usr/bin/env python3
"""Comprehensive reassessment of aggregated_results.json availability & completeness.

Scope (per user request):
  - Trackers/ResultsTracker.csv      restricts processing to this exact PXD set
                                      and its final_aggregated_results path is
                                      included as one entry per PXD
  - HAMLETruns/                      live current-run outputs
  - store/                           flat + versioned snapshots
  - assets/FileLists/*.json          plain-text path inventories for
                                      ACCESS_CPUv2 / ACCESS_GPUv1 / CyVerse / ROAR
                                      (read directly; no intermediate tmp.csv)

Some assets/FileLists entries point at paths that no longer exist live (they were
recorded on other clusters) but are backed up in large tarballs under
/scratch/ims86. This script resolves those paths against one-time tar content
indices (built separately, see build_tar_indices()) and, where found, extracts
the JSON content directly from the archive (no full extraction to disk) to run
the same "4 key areas" completeness check used for live files.

4 key areas (confirmed with user):
  1. runAssessor
  2. organism_identification.results
  3. modification_site_fractions
  4. Search_and_modification_results

Output: reports/aggregated_results_reassessment.json
  {
    "PXD######": {
      "paths": [
        {
          "path": str,
          "source": str,          # HAMLETruns | store_flat | store_versioned:<ver>
                                   # | FileList:<pool>
          "exists": bool,
          "in_tar": bool,
          "tar_name": str | null,
          "size_bytes": int | null,
          "is_agentic_metadata_copy": bool,
          "key_areas": {...} | null,
          "error": str | null
        },
        ...
      ],
      "summary": {"total_paths": int, "any_fully_populated": bool}
    }
  }
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DEFAULT_WORKERS = 16

REPO_ROOT = Path(__file__).resolve().parents[2]
HAMLETRUNS_DIR = REPO_ROOT / "HAMLETruns"
STORE_DIR = REPO_ROOT / "store"
FILELISTS_DIR = REPO_ROOT / "assets" / "FileLists"
RESULTS_TRACKER_PATH = REPO_ROOT / "Trackers" / "ResultsTracker.csv"
OUTPUT_PATH = REPO_ROOT / "reports" / "aggregated_results_reassessment.json"

sys.path.insert(0, str(REPO_ROOT / "slurm" / "v3.0.1"))
from verify_aggregate import informative, organism_populated, modifications_populated  # noqa: E402

ZSTD_BIN = "/storage/icds/sw8/pkg/linux-x86_64_v3/zstd-1.5.7-dgyrlmwflwywcqqcpqeklvujxjvvow4j/bin/zstd"

TAR_INDEX_DIR = Path("/scratch/ims86/hamlet_tar_indices")
ARCHIVES = {
    "ACCESS_CPUv2": {
        "path": Path("/scratch/ims86/HAMLET_ACCESS_CPU_vol2.tar.gz"),
        "index": TAR_INDEX_DIR / "HAMLET_ACCESS_CPU_vol2.index.txt",
        "kind": "gzip",
    },
    "ACCESS_GPUv1": {
        "path": Path("/scratch/ims86/HAMLET_ACCESS_GPU_vol1.tar.gz"),
        "index": TAR_INDEX_DIR / "HAMLET_ACCESS_GPU_vol1.index.txt",
        "kind": "gzip",
    },
    "HAMLET_store": {
        "path": Path("/scratch/ims86/HAMLET_store.tar.zst"),
        "index": TAR_INDEX_DIR / "HAMLET_store.index.txt",
        "kind": "zstd",
    },
}

KEY_AREAS = (
    "runAssessor",
    "organism_identification.results",
    "modification_site_fractions",
    "Search_and_modification_results",
)

TAR_LINE_RE = re.compile(r"^\S+\s+\S+\s+(\d+)\s+\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}\s+(.*)$")


def key_area_flags(data: dict) -> dict:
    assessor = data.get("runAssessor")
    files = assessor.get("files") if isinstance(assessor, dict) else None
    organism = data.get("organism_identification")
    search_results = data.get("Search_and_modification_results")
    if search_results is None:
        search_results = data.get("SAGE_results")
    return {
        "runAssessor": isinstance(files, dict) and any(
            isinstance(record, dict) and informative(record) for record in files.values()
        ),
        "organism_identification.results": (
            organism_populated(organism.get("results")) if isinstance(organism, dict) else False
        ),
        "modification_site_fractions": modifications_populated(data.get("modification_site_fractions")),
        "Search_and_modification_results": informative(search_results) if search_results is not None else False,
    }


def load_tar_index(index_path: Path) -> dict:
    """Parse a `tar -tv` listing into {member_path: size_bytes}."""
    index = {}
    if not index_path.exists():
        return index
    with index_path.open(errors="replace") as handle:
        for line in handle:
            match = TAR_LINE_RE.match(line.rstrip("\n"))
            if not match:
                continue
            size, member_path = match.groups()
            if member_path.endswith("/"):
                continue  # directory entry
            index[member_path] = int(size)
    return index


def extract_members(archive_key: str, members: list[str]) -> dict:
    """Extract multiple members from one archive in a single sequential pass.

    Returns {member_path: bytes_or_None}. None indicates extraction failed
    (e.g. not actually present despite being in the index, corrupt archive).
    """
    if not members:
        return {}
    archive = ARCHIVES[archive_key]
    if archive["kind"] == "gzip":
        cmd = ["tar", "-xzf", str(archive["path"]), "-O", *members]
        proc = subprocess.run(cmd, capture_output=True)
    else:
        zstd_proc = subprocess.Popen([ZSTD_BIN, "-dc", str(archive["path"])], stdout=subprocess.PIPE)
        tar_proc = subprocess.run(
            ["tar", "-x", "-O", *members], stdin=zstd_proc.stdout, capture_output=True
        )
        zstd_proc.stdout.close()
        zstd_proc.wait()
        proc = tar_proc

    # tar -O concatenates matched members in archive order with no separators.
    # Each member is a standalone JSON document, so split via raw_decode.
    blob = proc.stdout
    try:
        text = blob.decode("utf-8", errors="replace")
    except Exception:
        return {member: None for member in members}

    decoder = json.JSONDecoder()
    results = {}
    pos = 0
    text_len = len(text)
    extracted_in_order = []
    while pos < text_len:
        while pos < text_len and text[pos].isspace():
            pos += 1
        if pos >= text_len:
            break
        try:
            _obj, end = decoder.raw_decode(text, pos)
        except json.JSONDecodeError:
            break
        extracted_in_order.append(text[pos:end])
        pos = end

    # We can't reliably map extracted blobs back to specific member names
    # (tar emits them in archive order, not request order) when count differs
    # from what was requested, so fall back to per-member extraction for any
    # that didn't cleanly decode in bulk.
    if len(extracted_in_order) == len(members):
        for member, raw in zip(members, extracted_in_order):
            results[member] = raw
        return results

    for member in members:
        results[member] = _extract_single_member(archive_key, member)
    return results


def _extract_single_member(archive_key: str, member: str) -> str | None:
    archive = ARCHIVES[archive_key]
    try:
        if archive["kind"] == "gzip":
            proc = subprocess.run(
                ["tar", "-xzf", str(archive["path"]), "-O", member], capture_output=True
            )
        else:
            zstd_proc = subprocess.Popen([ZSTD_BIN, "-dc", str(archive["path"])], stdout=subprocess.PIPE)
            proc = subprocess.run(["tar", "-x", "-O", member], stdin=zstd_proc.stdout, capture_output=True)
            zstd_proc.stdout.close()
            zstd_proc.wait()
    except Exception:
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    return proc.stdout.decode("utf-8", errors="replace")


def resolve_filelist_entry(pool: str, listed_path: str, tar_indices: dict):
    """Return (exists, in_tar, tar_name, size_bytes, member_path_or_None)."""
    if pool == "ROAR":
        p = Path(listed_path)
        if p.exists():
            return True, False, None, p.stat().st_size, None
        return False, False, None, None, None

    if pool == "ACCESS_CPUv2":
        prefix = "/scratch/ims86/HAMLET_ACCESS_CPU_vol2/"
        member = listed_path[len(prefix):] if listed_path.startswith(prefix) else listed_path
        index = tar_indices["ACCESS_CPUv2"]
        if member in index:
            return True, True, "HAMLET_ACCESS_CPU_vol2.tar.gz", index[member], member
        return False, False, None, None, None

    if pool == "ACCESS_GPUv1":
        member = listed_path  # already relative, matches tar member paths directly
        index = tar_indices["ACCESS_GPUv1"]
        if member in index:
            return True, True, "HAMLET_ACCESS_GPU_vol1.tar.gz", index[member], member
        return False, False, None, None, None

    if pool == "CyVerse":
        prefix = "/scratch/ims86/HAMLET_CyVerse/"
        suffix = listed_path[len(prefix):] if listed_path.startswith(prefix) else listed_path
        candidate = f"HAMLET/{suffix}"
        index = tar_indices["HAMLET_store"]
        if candidate in index:
            return True, True, "HAMLET_store.tar.zst", index[candidate], candidate
        return False, False, None, None, None

    return False, False, None, None, None


WALK_CACHE_DIR = Path("/tmp/hamlet_reassess_cache")

# Nextflow work/ dirs hold ephemeral per-task staging caches with enormous
# directory counts, and spectral_files/ holds raw/mzML inputs (never JSON
# results); both only ever duplicate/precede the canonical copy under
# results/, so pruning them avoids walking the vast majority of HAMLETruns.
SKIP_DIRNAMES = {"work", "spectral_files"}


def discover_walk(root: Path, source_label_fn, cache_name=None, use_cache=False):
    found = []
    if not root.exists():
        return found

    cache_path = WALK_CACHE_DIR / f"{cache_name}.txt" if cache_name else None
    if use_cache and cache_path and cache_path.exists():
        paths = [Path(line.rstrip("\n")) for line in cache_path.open()]
    else:
        paths = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRNAMES]
            for fname in filenames:
                if fname.endswith("_aggregated_results.json"):
                    paths.append(Path(dirpath) / fname)
        if cache_path:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            with cache_path.open("w") as handle:
                handle.writelines(f"{p}\n" for p in paths)

    for path in paths:
        if path.is_file():
            found.append((path, source_label_fn(path)))
    return found


def store_source_label(path: Path) -> str:
    try:
        rel = path.relative_to(STORE_DIR / "aggregated_results_files")
    except ValueError:
        return "store_other"
    parts = rel.parts
    if len(parts) >= 2 and re.match(r"^v\d+\.\d+\.\d+$", parts[0]):
        return f"store_versioned:{parts[0]}"
    return "store_flat"


def assess_live_file(path: Path) -> dict:
    entry = {
        "path": str(path),
        "exists": True,
        "in_tar": False,
        "tar_name": None,
        "size_bytes": path.stat().st_size,
        "is_agentic_metadata_copy": "agentic_metadata" in path.parts,
        "key_areas": None,
        "error": None,
    }
    try:
        with path.open() as handle:
            data = json.load(handle)
        entry["key_areas"] = key_area_flags(data)
    except Exception as exc:  # noqa: BLE001
        entry["error"] = f"{type(exc).__name__}: {exc}"
    return entry


def _assess_live_job(job: tuple[str, Path, str]) -> tuple[str, dict]:
    """Worker for ThreadPoolExecutor: (pxd, path, source) -> (pxd, entry)."""
    pxd, path, source = job
    entry = assess_live_file(path)
    entry["source"] = source
    return pxd, entry


def load_results_tracker() -> dict:
    """Return {pxd: final_aggregated_results_path_or_""} in ResultsTracker.csv row order."""
    tracker: dict = {}
    with RESULTS_TRACKER_PATH.open(newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            tracker[row["PXD"]] = row.get("final_aggregated_results", "").strip()
    return tracker


def discover_filelist_entries() -> list[tuple[str, str, str]]:
    """Yield (pool, pxd, listed_path) for every line in assets/FileLists/*.json."""
    entries = []
    for filelist_path in sorted(FILELISTS_DIR.glob("*.json")):
        pool_match = re.match(r"^(.+?)_HAMLET_aggregated_results", filelist_path.name)
        pool = pool_match.group(1) if pool_match else "unknown"
        with filelist_path.open(errors="replace") as handle:
            for line in handle:
                listed_path = line.strip()
                if not listed_path:
                    continue
                pxd_match = re.search(r"(PXD\d+)", listed_path)
                if not pxd_match:
                    continue
                entries.append((pool, pxd_match.group(1), listed_path))
    return entries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit-pxds", type=int, default=None,
                         help="Only process the first N PXDs from ResultsTracker.csv (for smoke testing)")
    parser.add_argument("--skip-tar-content", action="store_true",
                         help="Only check tar membership/size, skip JSON extraction+completeness checks")
    parser.add_argument("--use-walk-cache", action="store_true",
                         help="Reuse the cached HAMLETruns/store file listing from a prior run instead of re-walking")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS,
                         help="Thread pool size for concurrent file stat/read/json.load and tar extraction (I/O-bound)")
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    args = parser.parse_args()

    tracker = load_results_tracker()
    allowed_pxds = list(tracker.keys())
    if args.limit_pxds:
        allowed_pxds = allowed_pxds[: args.limit_pxds]
    allowed_pxds_set = set(allowed_pxds)

    results: dict = {pxd: {"paths": []} for pxd in allowed_pxds}

    # 1. Trackers/ResultsTracker.csv final_aggregated_results path
    live_jobs: list[tuple[str, Path, str]] = []
    for pxd in allowed_pxds:
        final_path = tracker[pxd]
        if not final_path:
            continue
        final_path_obj = Path(final_path)
        if final_path_obj.is_file():
            live_jobs.append((pxd, final_path_obj, "ResultsTracker"))
        else:
            results[pxd]["paths"].append({
                "path": final_path,
                "source": "ResultsTracker",
                "exists": False,
                "in_tar": False,
                "tar_name": None,
                "size_bytes": None,
                "is_agentic_metadata_copy": "agentic_metadata" in final_path_obj.parts,
                "key_areas": None,
                "error": "not_found",
            })

    # 2. HAMLETruns/
    for path, _ in discover_walk(HAMLETRUNS_DIR, lambda p: None, "hamletruns", args.use_walk_cache):
        pxd_match = re.match(r"^(PXD\d+)", path.name)
        if not pxd_match or pxd_match.group(1) not in allowed_pxds_set:
            continue
        live_jobs.append((pxd_match.group(1), path, "HAMLETruns"))

    # 3. store/
    for path, _ in discover_walk(STORE_DIR / "aggregated_results_files", lambda p: None, "store", args.use_walk_cache):
        pxd_match = re.match(r"^(PXD\d+)", path.name)
        if not pxd_match or pxd_match.group(1) not in allowed_pxds_set:
            continue
        live_jobs.append((pxd_match.group(1), path, store_source_label(path)))

    # Sections 1-3 are pure I/O (stat + open + json.load) per file, so fan them
    # out across threads rather than processing one file at a time.
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for pxd, entry in pool.map(_assess_live_job, live_jobs):
            results[pxd]["paths"].append(entry)

    # 4. assets/FileLists/* (read directly, restricted to ResultsTracker PXDs)
    with ThreadPoolExecutor(max_workers=len(ARCHIVES)) as pool:
        tar_indices = dict(zip(
            ARCHIVES.keys(),
            pool.map(lambda cfg: load_tar_index(cfg["index"]), ARCHIVES.values()),
        ))
    pending_extractions: dict = {}  # archive_key -> list of (member_path, entry_dict)
    live_filelist_jobs: list[tuple[dict, Path]] = []  # (entry, path) needing a direct json.load

    for pool_name, pxd, listed_path in discover_filelist_entries():
        if pxd not in allowed_pxds_set:
            continue
        is_agentic = "agentic_metadata" in listed_path

        exists, in_tar, tar_name, size_bytes, member_path = resolve_filelist_entry(
            pool_name, listed_path, tar_indices
        )
        entry = {
            "path": listed_path,
            "source": f"FileList:{pool_name}",
            "exists": exists,
            "in_tar": in_tar,
            "tar_name": tar_name,
            "size_bytes": size_bytes,
            "is_agentic_metadata_copy": is_agentic,
            "key_areas": None,
            "error": None if exists else "not_found (live filesystem and known tar indices checked)",
        }
        results[pxd]["paths"].append(entry)

        if exists and in_tar and not args.skip_tar_content:
            archive_key = {
                "HAMLET_ACCESS_CPU_vol2.tar.gz": "ACCESS_CPUv2",
                "HAMLET_ACCESS_GPU_vol1.tar.gz": "ACCESS_GPUv1",
                "HAMLET_store.tar.zst": "HAMLET_store",
            }[tar_name]
            pending_extractions.setdefault(archive_key, []).append((member_path, entry))
        elif exists and not in_tar:
            live_filelist_jobs.append((entry, Path(listed_path)))

    def _parse_live_filelist_entry(job: tuple[dict, Path]) -> None:
        entry, p = job
        try:
            with p.open() as fh:
                data = json.load(fh)
            entry["key_areas"] = key_area_flags(data)
        except Exception as exc:  # noqa: BLE001
            entry["error"] = f"{type(exc).__name__}: {exc}"

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(_parse_live_filelist_entry, live_filelist_jobs))

    # Batch-extract tar content: each archive is one sequential subprocess pass
    # internally, but the (up to 3) archives themselves run concurrently.
    def _extract_archive(archive_key: str) -> tuple[str, dict]:
        members = [m for m, _ in pending_extractions[archive_key]]
        return archive_key, extract_members(archive_key, members)

    if pending_extractions:
        with ThreadPoolExecutor(max_workers=len(pending_extractions)) as pool:
            extracted_by_archive = dict(pool.map(_extract_archive, pending_extractions.keys()))
        for archive_key, items in pending_extractions.items():
            extracted = extracted_by_archive[archive_key]
            for member, entry in items:
                raw = extracted.get(member)
                if raw is None:
                    entry["error"] = "extraction_failed"
                    continue
                try:
                    data = json.loads(raw)
                    entry["key_areas"] = key_area_flags(data)
                except Exception as exc:  # noqa: BLE001
                    entry["error"] = f"{type(exc).__name__}: {exc}"

    # Summaries
    for pxd, record in results.items():
        total = len(record["paths"])
        any_fully = any(
            p["key_areas"] and all(p["key_areas"].values()) for p in record["paths"]
        )
        record["summary"] = {"total_paths": total, "any_fully_populated": any_fully}

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w") as handle:
        json.dump(results, handle, indent=2, sort_keys=True)
    print(f"Wrote {len(results)} PXDs to {args.output}")


if __name__ == "__main__":
    main()
