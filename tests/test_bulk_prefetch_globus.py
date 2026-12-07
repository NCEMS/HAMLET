import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/python"))
import bulk_prefetch_mzml as bulk


def test_skipped_globus_file_is_not_downloaded_again(tmp_path):
    records = [
        {"file_name": "present.raw", "ftp_url": "ftp://example/present.raw"},
        {"file_name": "missing.raw", "ftp_url": "ftp://example/missing.raw"},
    ]
    pxd_dir = tmp_path / "PXD000001"
    pxd_dir.mkdir()
    (pxd_dir / "present.raw").write_bytes(b"raw")
    final_mzml = [str(pxd_dir / "present.mzML"), str(pxd_dir / "unrelated.mzML")]
    with patch.object(bulk, "fetch_pride_project_and_files", return_value={"files": []}), \
         patch.object(bulk, "select_raw_file_records", return_value=records), \
         patch.object(bulk, "check_existing_mzml_files", side_effect=[(False, []), (True, final_mzml)]), \
         patch.object(bulk, "validate_mzml_file", return_value=(True, "")), \
         patch.object(bulk, "transfer_files_via_globus"), \
         patch.object(bulk, "convert_one", return_value=True) as convert:
        result = bulk.process_pxd(
            "PXD000001", str(tmp_path), None, False, 4, 1, True, "source", "dest", str(tmp_path)
        )
    assert convert.call_count == 1
    assert convert.call_args.args[0]["file_name"] == "present.raw"
    assert result["missing_files"] == ["missing.raw"]
    assert result["converted"] == 1
    assert result["failed"] == 1
    assert not json.loads((pxd_dir / "fetch_inventory.json").read_text())["complete"]


def test_main_passes_separate_download_and_conversion_concurrency(tmp_path, monkeypatch):
    pxd_list = tmp_path / "pxds.txt"
    pxd_list.write_text("PXD000001\n")
    monkeypatch.setattr(sys, "argv", [
        "bulk_prefetch_mzml.py", "--pxd-list", str(pxd_list),
        "--dest-dir", str(tmp_path), "--download-concurrency", "3",
        "--conversion-concurrency", "7",
    ])
    result = {"pxd": "PXD000001", "selected": 1, "converted": 1, "failed": 0}
    with patch.object(bulk, "process_pxd", return_value=result) as process:
        bulk.main()
    assert process.call_args.kwargs["download_concurrency"] == 3
    assert process.call_args.kwargs["concurrency"] == 7


def test_fatal_globus_error_stops_batch_and_writes_summary(tmp_path, monkeypatch):
    pxd_list = tmp_path / "pxds.txt"
    pxd_list.write_text("PXD000001\nPXD000002\n")
    summary = tmp_path / "summary.json"
    monkeypatch.setattr(sys, "argv", [
        "bulk_prefetch_mzml.py", "--pxd-list", str(pxd_list),
        "--dest-dir", str(tmp_path), "--summary-json", str(summary), "--use-globus",
    ])
    with patch.object(bulk.shutil, "which", return_value="globus"), patch.object(
        bulk, "process_pxd", side_effect=bulk.GlobusTransferError("Session reauthentication required")
    ) as process:
        with pytest.raises(SystemExit) as error:
            bulk.main()
    assert error.value.code == 1
    assert process.call_count == 1
    assert json.loads(summary.read_text())[0]["error"] == "Session reauthentication required"


def test_incomplete_pxd_continues_batch_but_exits_nonzero(tmp_path, monkeypatch):
    pxd_list = tmp_path / "pxds.txt"
    pxd_list.write_text("PXD000001\nPXD000002\n")
    summary = tmp_path / "summary.json"
    monkeypatch.setattr(sys, "argv", [
        "bulk_prefetch_mzml.py", "--pxd-list", str(pxd_list),
        "--dest-dir", str(tmp_path), "--summary-json", str(summary),
    ])
    results = [
        {"pxd": "PXD000001", "selected": 2, "converted": 1, "failed": 1},
        {"pxd": "PXD000002", "selected": 1, "converted": 1, "failed": 0},
    ]
    with patch.object(bulk, "process_pxd", side_effect=results) as process:
        with pytest.raises(SystemExit) as error:
            bulk.main()
    assert error.value.code == 1
    assert process.call_count == 2
    assert json.loads(summary.read_text()) == results
