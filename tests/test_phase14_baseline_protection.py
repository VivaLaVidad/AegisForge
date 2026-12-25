"""Phase 14 Stage A — Automated Visual Quality Baseline Protection & Regression Firewall Tests."""

from __future__ import annotations

import importlib.util
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GATE_SCRIPT = REPO_ROOT / "ue5_rift_echoes" / "Tools" / "phase14_visual_regression_gate.py"


def _load_gate_module():
    spec = importlib.util.spec_from_file_location("phase14_visual_regression_gate", GATE_SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_p14_stage_a_visual_baseline_firewall_passes(tmp_path: Path) -> None:
    gate = _load_gate_module()
    # Isolate pytest output to tmp_path so running pytest never mutates tracked artifacts/phase14/visual_baseline/visual_regression_gate_last_run.json
    gate.GATE_REPORT_PATH = tmp_path / "visual_regression_gate_last_run.json"
    rep = gate.check_baseline()
    assert rep["gate_passed"] is True, f"Visual Baseline Firewall Violations: {rep['violations']}"
    assert rep["checked_immutable_assets"] >= 100
    assert rep["checked_baseline_shots"] == 4
    assert rep["git_tag_commit"].startswith("d81a44a")


def test_p14_stage_a_regression_gate_rejects_degraded_before_screenshot() -> None:
    """Prove the visual regression gate ACTUALLY BLOCKS a known degraded visual state (Phase 12.1 mannequins)."""
    gate = _load_gate_module()
    baseline_shot = REPO_ROOT / "artifacts" / "phase14" / "visual_baseline" / "screenshots" / "wave1_idle_baseline.png"
    degraded_before = REPO_ROOT / "artifacts" / "phase13" / "before" / "01_before_wave1_ordinary_combat_p121.png"
    cmp_res = gate.compare_visual_frames(baseline_shot, degraded_before)
    assert cmp_res["passed"] is False, "Visual regression gate MUST reject Phase 12.1 blocky mannequin regression!"
    assert any("COMPOSITION_REGRESSION" in f or "PALETTE_DRIFT" in f for f in cmp_res["failures"])
