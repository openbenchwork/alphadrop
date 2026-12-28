from __future__ import annotations

import importlib.util
import io
import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from alphadrop import (
    composite_to_rgb,
    inspect_alpha,
    lossless_decode_alpha,
)

ROOT = Path(__file__).resolve().parents[1]


def _load_module(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check_gate = _load_module("alphadrop_check_gate", "experiments/check_gate.py")
run_evidence = _load_module("alphadrop_run_evidence", "experiments/run_evidence.py")


@pytest.fixture
def gate_root(tmp_path):
    shutil.copytree(ROOT / "reports", tmp_path / "reports")
    shutil.copy2(ROOT / "GATE.md", tmp_path / "GATE.md")
    return tmp_path


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _criterion(report, criterion_id):
    return next(item for item in report["criteria"] if item["id"] == criterion_id)


def _kill(report, kill_id):
    return next(item for item in report["kills"] if item["id"] == kill_id)


def test_checked_in_gate_is_fresh_and_passes():
    report = check_gate.build_report(ROOT)
    assert report["gate_passed"] is True
    assert report["all_success_passed"] is True
    assert report["kill_triggered"] is False
    assert all(item["passed"] for item in report["criteria"])
    assert not any(item["triggered"] for item in report["kills"])
    assert _read(ROOT / "reports" / "gate.json") == report
    ok, message = check_gate.check_fresh(ROOT)
    assert ok, message
    loads = _criterion(report, "loads")["observed"]
    assert loads["loads"] == {"executed": 192, "errors": 0}
    assert loads["oracle"] == {"agreements": 192}
    findings = _criterion(report, "findings")["observed"]["findings"]
    assert findings["alpha_loss_cases"] >= 60
    assert findings["nonopaque_pixels"] >= 500
    assert findings["semitransparent_cases"] >= 20
    detector = _criterion(report, "detector")["observed"]
    assert detector["detector"]["recall"] == 1.0
    assert detector["controls"]["total"] >= 60
    assert detector["controls"]["false_positive_rate"] <= 0.02
    repair = _criterion(report, "repair")["observed"]["repair"]
    assert repair["exact"] >= 60
    assert repair["value_channel_changed"] == 0
    composite = _criterion(report, "composite")["observed"]["composite"]
    assert composite["exact"] >= 60
    assert composite["value_channel_changed"] == 0
    abstain = _criterion(report, "abstain")["observed"]["abstain"]
    assert abstain["total"] >= 25
    assert abstain["incorrectly_accepted"] == 0
    for digest in report["evidence_hashes"].values():
        assert isinstance(digest, str) and len(digest) == 64


def test_checked_in_evidence_matches_live_run():
    live = run_evidence.build_evidence()
    checked_in = _read(ROOT / "reports" / "evidence.json")
    assert live == checked_in


def test_live_pillow_alpha_drop_and_repair_sample():
    array = np.zeros((2, 2, 4), dtype=np.uint8)
    array[0, 0] = [200, 100, 50, 0]
    array[0, 1] = [200, 100, 50, 128]
    array[1, 0] = [10, 20, 30, 255]
    array[1, 1] = [40, 50, 60, 64]
    image = Image.fromarray(array, mode="RGBA")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    loaded = Image.open(io.BytesIO(buffer.getvalue()))
    loaded.load()
    report = inspect_alpha(loaded)
    assert report.alpha_loss is True
    assert report.nonopaque_pixels == 3
    assert report.semitransparent_pixels == 2
    default_rgb = np.asarray(loaded.convert("RGB"))
    composite = np.asarray(composite_to_rgb(loaded, (0, 0, 0)))
    assert not np.array_equal(default_rgb, composite)
    decoded = lossless_decode_alpha(loaded)
    assert np.array_equal(decoded.values, np.asarray(loaded))


def test_freshness_detects_tampered_evidence(gate_root):
    check_gate.write_report(gate_root)
    assert check_gate.check_fresh(gate_root)[0] is True
    path = gate_root / "reports" / "evidence.json"
    evidence = _read(path)
    evidence["suite"] = "tampered-suite"
    _write(path, evidence)
    ok, message = check_gate.check_fresh(gate_root)
    assert not ok
    assert "stale or tampered" in message


def test_freshness_detects_tampered_gate_report(gate_root):
    check_gate.write_report(gate_root)
    path = gate_root / "reports" / "gate.json"
    report = _read(path)
    report["criteria"][0]["observed"]["loads"]["executed"] = 999
    _write(path, report)
    ok, message = check_gate.check_fresh(gate_root)
    assert not ok
    assert "stale or tampered" in message


def test_missing_gate_report_fails_check(gate_root):
    (gate_root / "reports" / "gate.json").unlink()
    ok, message = check_gate.check_fresh(gate_root)
    assert not ok
    assert "missing" in message


@pytest.mark.parametrize("missing", ["reports/evidence.json", "GATE.md"])
def test_missing_evidence_fails_closed(gate_root, missing):
    (gate_root / missing).unlink()
    report = check_gate.build_report(gate_root)
    assert report["gate_passed"] is False
    assert report["all_success_passed"] is False
    assert report["kill_triggered"] is True
    assert _kill(report, "required_evidence_missing_or_corrupt")["triggered"] is True
    assert _criterion(report, "evidence_integrity")["passed"] is False


def test_corrupt_evidence_fails_closed(gate_root):
    (gate_root / "reports" / "evidence.json").write_text("{not json", encoding="utf-8")
    report = check_gate.build_report(gate_root)
    assert report["gate_passed"] is False
    assert _kill(report, "required_evidence_missing_or_corrupt")["triggered"] is True
    assert any(
        "JSONDecodeError" in issue
        for issue in _criterion(report, "evidence_integrity")["observed"]["missing_or_invalid"]
    )


def test_gate_recomputes_from_rows_after_row_deletion(gate_root):
    path = gate_root / "reports" / "evidence.json"
    evidence = _read(path)
    defects = [row for row in evidence["load_cases"] if row["role"] == "defect"]
    controls = [row for row in evidence["load_cases"] if row["role"] == "control"]
    evidence["load_cases"] = defects[:50] + controls
    _write(path, evidence)
    report = check_gate.build_report(gate_root)
    findings = _criterion(report, "findings")["observed"]["findings"]
    assert findings["alpha_loss_cases"] == 50
    assert _criterion(report, "findings")["passed"] is False
    assert report["gate_passed"] is False


def test_repair_change_tamper_triggers_kill(gate_root):
    path = gate_root / "reports" / "evidence.json"
    evidence = _read(path)
    evidence["repair_cases"][0]["value_channel_changed"] = 1
    _write(path, evidence)
    report = check_gate.build_report(gate_root)
    assert report["gate_passed"] is False
    assert _criterion(report, "repair")["passed"] is False
    assert _kill(report, "preserving_or_composite_changed_pixel_channel_shape")[
        "triggered"
    ] is True
    check_gate.write_report(gate_root, report)
    ok, message = check_gate.check_fresh(gate_root)
    assert not ok
    assert "gate failed" in message


def test_composite_change_tamper_triggers_kill(gate_root):
    path = gate_root / "reports" / "evidence.json"
    evidence = _read(path)
    evidence["composite_cases"][0]["value_channel_changed"] = 2
    _write(path, evidence)
    report = check_gate.build_report(gate_root)
    assert report["gate_passed"] is False
    assert _criterion(report, "composite")["passed"] is False
    assert _kill(report, "preserving_or_composite_changed_pixel_channel_shape")[
        "triggered"
    ] is True


def test_abstain_acceptance_tamper_triggers_kill(gate_root):
    path = gate_root / "reports" / "evidence.json"
    evidence = _read(path)
    evidence["abstain_cases"][0]["accepted"] = True
    _write(path, evidence)
    report = check_gate.build_report(gate_root)
    assert report["gate_passed"] is False
    assert _criterion(report, "abstain")["passed"] is False
    assert _kill(report, "unsupported_animated_multipage_accepted")["triggered"] is True


def test_pixel_stat_mismatch_tamper_fails_integrity(gate_root):
    path = gate_root / "reports" / "evidence.json"
    evidence = _read(path)
    evidence["load_cases"][0]["detector_nonopaque_pixels"] += 1
    _write(path, evidence)
    report = check_gate.build_report(gate_root)
    assert report["gate_passed"] is False
    assert _criterion(report, "evidence_integrity")["passed"] is False


def test_control_false_positive_tamper_fails_detector(gate_root):
    path = gate_root / "reports" / "evidence.json"
    evidence = _read(path)
    controls = [row for row in evidence["load_cases"] if row["role"] == "control"]
    for row in controls[:3]:
        row["detector_alpha_loss"] = True
    _write(path, evidence)
    report = check_gate.build_report(gate_root)
    detector = _criterion(report, "detector")["observed"]
    assert detector["controls"]["false_positives"] == 3
    assert detector["controls"]["false_positive_rate"] > 0.02
    assert _criterion(report, "detector")["passed"] is False
    assert report["gate_passed"] is False


def test_absolute_path_in_reports_triggers_kill_without_echo(gate_root):
    path = gate_root / "reports" / "evidence.json"
    evidence = _read(path)
    evidence["debug_note"] = "/home/example/leak"
    _write(path, evidence)
    report = check_gate.build_report(gate_root)
    assert report["gate_passed"] is False
    assert _kill(report, "machine_absolute_path_in_reports")["triggered"] is True
    assert _criterion(report, "evidence_integrity")["passed"] is False
    assert "/home/example" not in json.dumps(report)
