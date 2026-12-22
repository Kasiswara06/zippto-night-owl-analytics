"""Tests for dashboard file validation and missing-file diagnostics."""
from __future__ import annotations

from pathlib import Path

from dashboard.components.data_service import load_dashboard_bundle, validate_dashboard_files
from src.config import PROCESSED_DIR, RAW_DIR


def test_validate_dashboard_files_all_present():
    missing = validate_dashboard_files(PROCESSED_DIR, RAW_DIR)
    assert missing == [], f"Missing required dashboard files: {missing}"


def test_validate_dashboard_files_reports_exact_missing_path(tmp_path: Path):
    empty_proc = tmp_path / "processed"
    empty_raw = tmp_path / "raw"
    empty_proc.mkdir()
    empty_raw.mkdir()

    missing = validate_dashboard_files(empty_proc, empty_raw)
    missing_strs = [str(p) for p in missing]
    assert str(empty_raw / "customers.csv") in missing_strs
    assert str(empty_raw / "experiment_assignment.csv") in missing_strs
    assert str(empty_proc / "key_metrics.json") in missing_strs
    assert len(missing) == 18


def test_load_dashboard_bundle_includes_customers():
    bundle = load_dashboard_bundle()
    assert "customers" in bundle
    assert len(bundle["customers"]) == 42000
    assert set(["customer_id", "city", "signup_date"]).issubset(bundle["customers"].columns)
