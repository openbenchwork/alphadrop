#!/usr/bin/env python3
"""Automated local release gate for alphadrop.

Recomputes the pre-registered criteria in GATE.md from checked-in evidence rows in
reports/evidence.json, writes a deterministic path-free reports/gate.json, and fails closed
on missing, corrupt, or tampered evidence. ``--check`` verifies freshness and passing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
GATE_PATH = Path("reports/gate.json")
EVIDENCE_PATH = Path("reports/evidence.json")
CRITERIA_PATH = Path("GATE.md")

ALLOWED_ROLES = {"defect", "control"}
ALLOWED_ABSTAIN_EXCEPTIONS = {"UnsupportedImageError", "AmbiguousImageError"}

ABSOLUTE_PATH_PATTERNS = (
    re.compile(r"(?<![A-Za-z0-9._-])/(?:home|Users|root|tmp|mnt|private|var/folders)/"),
    re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:\\"),
)


def _sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_json(root: Path, rel: Path) -> tuple[Any | None, str | None]:
    path = root / rel
    if not path.is_file():
        return None, "missing"
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, type(exc).__name__


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_int_list(value: Any, length: int | None = None) -> bool:
    if not isinstance(value, list) or not all(_is_int(item) for item in value):
        return False
    if length is not None and len(value) != length:
        return False
    return True


def _validate_load_row(row: Any, label: str) -> list[str]:
    if not isinstance(row, dict):
        return [f"{label}: row not object"]
    issues: list[str] = []
    if not isinstance(row.get("id"), str):
        issues.append(f"{label}: bad id")
    if row.get("role") not in ALLOWED_ROLES:
        issues.append(f"{label}: bad role")
    for key in ("format", "mode", "mode_loaded"):
        if not isinstance(row.get(key), str):
            issues.append(f"{label}: bad {key}")
    for key in (
        "expected_alpha_loss",
        "oracle_alpha_loss",
        "detector_alpha_loss",
        "oracle_has_alpha",
        "detector_has_alpha",
    ):
        if not isinstance(row.get(key), bool):
            issues.append(f"{label}: bad {key}")
    for key in (
        "oracle_nonopaque_pixels",
        "detector_nonopaque_pixels",
        "oracle_semitransparent_pixels",
        "detector_semitransparent_pixels",
        "oracle_changed_pixels",
        "detector_changed_pixels",
    ):
        if not _is_int(row.get(key)) or row.get(key, -1) < 0:
            issues.append(f"{label}: bad {key}")
    if not isinstance(row.get("error"), (str, type(None))):
        issues.append(f"{label}: bad error")
    if not issues and row["expected_alpha_loss"] != (row["role"] == "defect"):
        issues.append(f"{label}: role/expected_alpha_loss disagree")
    return issues


def _validate_repair_row(row: Any, label: str) -> list[str]:
    if not isinstance(row, dict):
        return [f"{label}: row not object"]
    issues: list[str] = []
    if not isinstance(row.get("id"), str):
        issues.append(f"{label}: bad id")
    if row.get("role") not in ALLOWED_ROLES:
        issues.append(f"{label}: bad role")
    if not isinstance(row.get("decode_ok"), bool):
        issues.append(f"{label}: bad decode_ok")
    if not _is_int(row.get("value_channel_changed")) or row.get("value_channel_changed", -1) < 0:
        issues.append(f"{label}: bad value_channel_changed")
    if not isinstance(row.get("error"), (str, type(None))):
        issues.append(f"{label}: bad error")
    return issues


def _validate_composite_row(row: Any, label: str) -> list[str]:
    if not isinstance(row, dict):
        return [f"{label}: row not object"]
    issues: list[str] = []
    if not isinstance(row.get("id"), str):
        issues.append(f"{label}: bad id")
    if row.get("role") not in ALLOWED_ROLES:
        issues.append(f"{label}: bad role")
    background = row.get("background")
    if not _is_int_list(background, 3) or any(
        isinstance(item, bool) or item < 0 or item > 255 for item in background
    ):
        issues.append(f"{label}: bad background")
    if not isinstance(row.get("composite_ok"), bool):
        issues.append(f"{label}: bad composite_ok")
    if not _is_int(row.get("value_channel_changed")) or row.get("value_channel_changed", -1) < 0:
        issues.append(f"{label}: bad value_channel_changed")
    if not isinstance(row.get("error"), (str, type(None))):
        issues.append(f"{label}: bad error")
    return issues


def _validate_abstain_row(row: Any, label: str) -> list[str]:
    if not isinstance(row, dict):
        return [f"{label}: row not object"]
    issues: list[str] = []
    if not isinstance(row.get("id"), str):
        issues.append(f"{label}: bad id")
    if not isinstance(row.get("case_type"), str):
        issues.append(f"{label}: bad case_type")
    if not isinstance(row.get("accepted"), bool):
        issues.append(f"{label}: bad accepted")
    exception_types = row.get("exception_types")
    if not isinstance(exception_types, list) or not all(
        isinstance(item, str) for item in exception_types
    ):
        issues.append(f"{label}: bad exception_types")
    if not isinstance(row.get("error"), (str, type(None))):
        issues.append(f"{label}: bad error")
    return issues


def _scan_reports_for_absolute_paths(root: Path) -> list[str]:
    reports_dir = root / "reports"
    if not reports_dir.is_dir():
        return ["reports"]
    hits: set[str] = set()
    for path in sorted(reports_dir.rglob("*")):
        if not path.is_file() or path.suffix not in {".json", ".md"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for pattern in ABSOLUTE_PATH_PATTERNS:
            for match in pattern.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                hits.add(f"{path.relative_to(root).as_posix()}:{line}")
    return sorted(hits)


def _criterion(
    criterion_id: str,
    description: str,
    threshold: str,
    observed: Any,
    passed: bool,
) -> dict[str, Any]:
    return {
        "id": criterion_id,
        "description": description,
        "threshold": threshold,
        "observed": observed,
        "passed": bool(passed),
    }


def build_report(root: Path = ROOT) -> dict[str, Any]:
    """Recompute the gate from evidence rows under ``root``; never raises on bad data."""
    root = Path(root)
    evidence, load_error = _read_json(root, EVIDENCE_PATH)
    evidence_hash = _sha256_file(root / EVIDENCE_PATH)
    criteria_hash = _sha256_file(root / CRITERIA_PATH)
    evidence_hashes = {
        "GATE.md": criteria_hash,
        "reports/evidence.json": evidence_hash,
    }

    structure_issues: list[str] = []
    load_rows: list[dict[str, Any]] = []
    repair_rows: list[dict[str, Any]] = []
    composite_rows: list[dict[str, Any]] = []
    abstain_rows: list[dict[str, Any]] = []

    if load_error is not None or not isinstance(evidence, dict):
        structure_issues.append(f"reports/evidence.json: {load_error or 'not an object'}")
    else:
        if evidence.get("schema_version") != 1:
            structure_issues.append("evidence schema_version != 1")
        if not isinstance(evidence.get("suite"), str):
            structure_issues.append("evidence suite missing")
        for section, target, validator in (
            ("load_cases", load_rows, _validate_load_row),
            ("repair_cases", repair_rows, _validate_repair_row),
            ("composite_cases", composite_rows, _validate_composite_row),
            ("abstain_cases", abstain_rows, _validate_abstain_row),
        ):
            raw = evidence.get(section)
            if not isinstance(raw, list):
                structure_issues.append(f"evidence {section} is not a list")
                continue
            for index, row in enumerate(raw):
                issues = validator(row, f"{section}[{index}]")
                if issues:
                    structure_issues.extend(issues)
                    continue
                if isinstance(row, dict):
                    target.append(row)

    # Criterion 1: real Pillow loads/conversions + independent alpha oracle agreements.
    executed = len(load_rows)
    load_errors = sum(1 for row in load_rows if row.get("error") is not None)
    oracle_agreements = sum(
        1
        for row in load_rows
        if row.get("error") is None
        and row.get("oracle_alpha_loss") == row.get("expected_alpha_loss")
    )
    loads_passed = executed >= 160 and load_errors == 0 and oracle_agreements >= 160

    # Criterion 2: reproduced alpha loss cases, pixels, semitransparent cases.
    defect_rows = [row for row in load_rows if row.get("expected_alpha_loss") is True]
    alpha_loss_rows = [
        row
        for row in defect_rows
        if row.get("error") is None
        and row.get("oracle_alpha_loss") is True
        and row.get("detector_alpha_loss") is True
    ]
    alpha_loss_cases = len(alpha_loss_rows)
    nonopaque_pixels = sum(int(row.get("oracle_nonopaque_pixels", 0)) for row in alpha_loss_rows)
    semitransparent_cases = sum(
        1
        for row in alpha_loss_rows
        if row.get("oracle_semitransparent_pixels", 0) > 0
        and row.get("detector_semitransparent_pixels", 0) > 0
    )
    findings_passed = (
        alpha_loss_cases >= 60
        and nonopaque_pixels >= 500
        and semitransparent_cases >= 20
    )

    # Criterion 3: detector recall and opaque/RGB control false alarms.
    true_positives = sum(
        1
        for row in defect_rows
        if row.get("error") is None and row.get("detector_alpha_loss") is True
    )
    false_negatives = len(defect_rows) - true_positives
    denominator = true_positives + false_negatives
    recall = (true_positives / denominator) if denominator > 0 else 0.0
    controls = [row for row in load_rows if row.get("expected_alpha_loss") is False]
    controls_total = len(controls)
    controls_false_positives = sum(
        1 for row in controls if row.get("detector_alpha_loss") is True
    )
    controls_fp_rate = (
        controls_false_positives / controls_total if controls_total > 0 else 1.0
    )
    detector_passed = (
        recall == 1.0
        and controls_total >= 60
        and controls_fp_rate <= 0.02
    )
    oracle_detector_flag_mismatches = sum(
        1
        for row in load_rows
        if row.get("oracle_alpha_loss") != row.get("detector_alpha_loss")
    )
    pixel_stat_mismatches = sum(
        1
        for row in load_rows
        if (
            row.get("oracle_has_alpha") != row.get("detector_has_alpha")
            or row.get("oracle_nonopaque_pixels") != row.get("detector_nonopaque_pixels")
            or row.get("oracle_semitransparent_pixels")
            != row.get("detector_semitransparent_pixels")
            or row.get("oracle_changed_pixels") != row.get("detector_changed_pixels")
        )
    )

    # Criterion 4: lossless raw decode exactness.
    repair_exact = sum(
        1
        for row in repair_rows
        if row.get("error") is None
        and row.get("decode_ok") is True
        and row.get("value_channel_changed") == 0
    )
    repair_changed = sum(int(row.get("value_channel_changed", 0)) for row in repair_rows)
    repair_errors = sum(1 for row in repair_rows if row.get("error") is not None)
    repair_passed = repair_exact >= 60 and repair_changed == 0

    # Criterion 5: explicit composite exactness.
    composite_exact = sum(
        1
        for row in composite_rows
        if row.get("error") is None
        and row.get("composite_ok") is True
        and row.get("value_channel_changed") == 0
    )
    composite_changed = sum(
        int(row.get("value_channel_changed", 0)) for row in composite_rows
    )
    composite_errors = sum(1 for row in composite_rows if row.get("error") is not None)
    composite_passed = composite_exact >= 60 and composite_changed == 0

    # Criterion 6: abstention on unsupported/animated/multipage/ambiguous inputs.
    abstain_total = len(abstain_rows)
    incorrectly_accepted = sum(
        1 for row in abstain_rows if row.get("accepted") is not False
    )
    abstain_errors = sum(1 for row in abstain_rows if row.get("error") is not None)
    bad_abstain_exceptions = sum(
        1
        for row in abstain_rows
        if row.get("accepted") is False
        and (
            not row.get("exception_types")
            or any(
                exception_type not in ALLOWED_ABSTAIN_EXCEPTIONS
                for exception_type in row.get("exception_types", [])
            )
        )
    )
    abstain_passed = abstain_total >= 25 and incorrectly_accepted == 0

    # Criterion 7: evidence integrity and path-free reports.
    absolute_path_hits = _scan_reports_for_absolute_paths(root)
    missing_or_invalid = list(structure_issues)
    if evidence_hash is None:
        missing_or_invalid.append("reports/evidence.json: missing")
    if criteria_hash is None:
        missing_or_invalid.append("GATE.md: missing")
    if evidence_hash is not None and load_error is not None:
        missing_or_invalid.append(f"reports/evidence.json: {load_error}")
    if pixel_stat_mismatches:
        missing_or_invalid.append(f"pixel stat mismatches={pixel_stat_mismatches}")
    if repair_errors:
        missing_or_invalid.append(f"repair row errors={repair_errors}")
    if composite_errors:
        missing_or_invalid.append(f"composite row errors={composite_errors}")
    if abstain_errors:
        missing_or_invalid.append(f"abstain row errors={abstain_errors}")
    if bad_abstain_exceptions:
        missing_or_invalid.append(
            f"abstain unexpected exception types={bad_abstain_exceptions}"
        )
    if absolute_path_hits:
        missing_or_invalid.append(f"absolute path hits={len(absolute_path_hits)}")
    integrity_passed = not missing_or_invalid

    criteria = [
        _criterion(
            "loads",
            "Execute real Pillow alpha/mode load-conversion cases with an independent "
            "alpha-band oracle",
            "loads.executed >= 160 and loads.errors == 0 and oracle.agreements >= 160",
            {
                "loads": {"executed": executed, "errors": load_errors},
                "oracle": {"agreements": oracle_agreements},
            },
            loads_passed,
        ),
        _criterion(
            "findings",
            "Reproduce RGB conversions that silently drop non-opaque alpha, covering "
            "non-opaque and semitransparent pixels",
            "findings.alpha_loss_cases >= 60 and findings.nonopaque_pixels >= 500 and "
            "findings.semitransparent_cases >= 20",
            {
                "findings": {
                    "alpha_loss_cases": alpha_loss_cases,
                    "nonopaque_pixels": nonopaque_pixels,
                    "semitransparent_cases": semitransparent_cases,
                }
            },
            findings_passed,
        ),
        _criterion(
            "detector",
            "Detect all alpha-loss cases with false alarms <=2% on opaque/RGB controls",
            "detector.recall == 1.0 and controls.total >= 60 and "
            "controls.false_positive_rate <= 0.02",
            {
                "detector": {
                    "recall": recall,
                    "true_positives": true_positives,
                    "false_negatives": false_negatives,
                    "oracle_flag_mismatches": oracle_detector_flag_mismatches,
                },
                "controls": {
                    "total": controls_total,
                    "false_positives": controls_false_positives,
                    "false_positive_rate": controls_fp_rate,
                },
            },
            detector_passed,
        ),
        _criterion(
            "repair",
            "Alpha-preserving decode matches raw values/channels/shapes exactly",
            "repair.exact >= 60 and repair.value_channel_changed == 0",
            {
                "repair": {
                    "exact": repair_exact,
                    "value_channel_changed": repair_changed,
                    "errors": repair_errors,
                }
            },
            repair_passed,
        ),
        _criterion(
            "composite",
            "Explicit background composite matches the declared formula oracle exactly",
            "composite.exact >= 60 and composite.value_channel_changed == 0",
            {
                "composite": {
                    "exact": composite_exact,
                    "value_channel_changed": composite_changed,
                    "errors": composite_errors,
                }
            },
            composite_passed,
        ),
        _criterion(
            "abstain",
            "Refuse/abstain on unsupported, animated, multipage, and ambiguous inputs",
            "abstain.total >= 25 and abstain.incorrectly_accepted == 0",
            {
                "abstain": {
                    "total": abstain_total,
                    "incorrectly_accepted": incorrectly_accepted,
                    "unexpected_exceptions": bad_abstain_exceptions,
                }
            },
            abstain_passed,
        ),
        _criterion(
            "evidence_integrity",
            "Checked-in evidence is present, parseable, self-consistent, and reports are "
            "path-free",
            "no missing/corrupt/malformed evidence; 0 pixel-stat mismatches; 0 repair/"
            "composite/abstain errors; 0 unexpected abstain exceptions; 0 absolute-path "
            "hits; evidence hashes present",
            {
                "evidence_hashes": evidence_hashes,
                "missing_or_invalid": missing_or_invalid,
                "absolute_path_hits": absolute_path_hits,
                "pixel_stat_mismatches": pixel_stat_mismatches,
                "repair_errors": repair_errors,
                "composite_errors": composite_errors,
                "abstain_errors": abstain_errors,
                "bad_abstain_exceptions": bad_abstain_exceptions,
            },
            integrity_passed,
        ),
    ]

    kills = [
        {
            "id": "no_alpha_loss_reproduced",
            "description": "Kill if no alpha loss is reproduced with pinned Pillow",
            "observed": {"alpha_loss_cases": alpha_loss_cases},
            "triggered": alpha_loss_cases < 1,
        },
        {
            "id": "preserving_or_composite_changed_pixel_channel_shape",
            "description": "Kill if any preserving or composite repair changes a supported "
            "pixel, channel, or shape",
            "observed": {
                "repair_value_channel_changed": repair_changed,
                "composite_value_channel_changed": composite_changed,
            },
            "triggered": repair_changed > 0 or composite_changed > 0,
        },
        {
            "id": "unsupported_animated_multipage_accepted",
            "description": "Kill if an unsupported/animated/multipage input receives a "
            "definitive decode/inspection",
            "observed": {"incorrectly_accepted": incorrectly_accepted},
            "triggered": incorrectly_accepted > 0,
        },
        {
            "id": "required_evidence_missing_or_corrupt",
            "description": "Kill if required evidence or criteria file is missing, "
            "unreadable, or malformed",
            "observed": {"missing_or_invalid": missing_or_invalid},
            "triggered": bool(missing_or_invalid),
        },
        {
            "id": "machine_absolute_path_in_reports",
            "description": "Kill if reports contain machine-specific absolute paths",
            "observed": {"absolute_path_hits": absolute_path_hits},
            "triggered": bool(absolute_path_hits),
        },
    ]

    all_success_passed = all(item["passed"] for item in criteria)
    kill_triggered = any(item["triggered"] for item in kills)
    gate_passed = all_success_passed and not kill_triggered

    return {
        "schema_version": 1,
        "gate": "alphadrop-v0.1.0",
        "all_success_passed": all_success_passed,
        "kill_triggered": kill_triggered,
        "gate_passed": gate_passed,
        "thresholds": {
            "loads_executed_min": 160,
            "loads_errors_max": 0,
            "oracle_agreements_min": 160,
            "alpha_loss_cases_min": 60,
            "nonopaque_pixels_min": 500,
            "semitransparent_cases_min": 20,
            "detector_recall": 1.0,
            "controls_total_min": 60,
            "controls_false_positive_rate_max": 0.02,
            "repair_exact_min": 60,
            "repair_value_channel_changed_max": 0,
            "composite_exact_min": 60,
            "composite_value_channel_changed_max": 0,
            "abstain_total_min": 25,
            "abstain_incorrectly_accepted_max": 0,
        },
        "criteria": criteria,
        "kills": kills,
        "flags": {
            "bounded_deterministic_suite": True,
            "real_pinned_pillow_load_save_convert": True,
            "independent_alpha_band_oracle": True,
            "declared_composite_formula": "out_c = (src_c * alpha + bg_c * (255 - alpha) + 127) // 255",
            "not_a_proof_of_all_image_pipelines": True,
            "load_cases": executed,
            "defect_cases": len(defect_rows),
            "control_cases": controls_total,
            "repair_cases": len(repair_rows),
            "composite_cases": len(composite_rows),
            "abstain_cases": abstain_total,
        },
        "evidence_hashes": evidence_hashes,
    }


def _render(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def write_report(root: Path = ROOT, report: dict[str, Any] | None = None) -> dict[str, Any]:
    root = Path(root)
    report = report if report is not None else build_report(root)
    path = root / GATE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_render(report), encoding="utf-8")
    return report


def check_fresh(root: Path = ROOT) -> tuple[bool, str]:
    root = Path(root)
    path = root / GATE_PATH
    if not path.is_file():
        return False, f"{GATE_PATH.as_posix()} missing; run check_gate.py"
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return False, f"{GATE_PATH.as_posix()} invalid: {type(exc).__name__}"
    current = build_report(root)
    if stored != current:
        return False, f"{GATE_PATH.as_posix()} is stale or tampered; rerun check_gate.py"
    if current.get("gate_passed") is not True:
        failed = [item["id"] for item in current["criteria"] if not item["passed"]]
        triggered = [item["id"] for item in current["kills"] if item["triggered"]]
        return False, f"gate failed: criteria={failed} kills={triggered}"
    return True, "gate fresh and passed"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="alphadrop local release gate")
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify reports/gate.json is fresh and passing without writing",
    )
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    root = args.root.resolve()

    if args.check:
        ok, message = check_fresh(root)
        print(message)
        return 0 if ok else 1

    report = write_report(root)
    failed = [item["id"] for item in report["criteria"] if not item["passed"]]
    triggered = [item["id"] for item in report["kills"] if item["triggered"]]
    print(f"gate_passed={str(report['gate_passed']).lower()}")
    print(f"wrote {GATE_PATH.as_posix()} under {root.name}")
    if failed:
        print(f"failed criteria: {', '.join(failed)}")
    if triggered:
        print(f"triggered kills: {', '.join(triggered)}")
    return 0 if report["gate_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
