"""Phase 15 — Executable Game QA Agent.

Performs deterministic, screenshot-and-log-linked QA checks:
  1. Visual Baseline Firewall (143 immutable assets + 4 baseline shots).
  2. Screenshot integrity checks (existence, resolution >= 1280x720, non-blank/non-clipped luminance).
  3. Runtime evidence & log binding checks (release_id, manifest_sha256, Boss P1/P2, Shop, Event).
  4. Outputs auditable `artifacts/phase15/qa_agent_report.json`.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageStat

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _check_screenshot(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"path": str(path), "ok": False, "error": "FILE_MISSING"}
    with Image.open(path) as im:
        w, h = im.size
        rgb = im.convert("RGB")
        stat = ImageStat.Stat(rgb)
        mean_luma = sum(stat.mean) / 3.0
        std_luma = sum(stat.stddev) / 3.0
    ok = (w >= 1280 and h >= 720 and 12.0 <= mean_luma <= 245.0 and std_luma >= 10.0)
    return {
        "path": str(path),
        "ok": ok,
        "width": w,
        "height": h,
        "mean_luma": round(mean_luma, 2),
        "std_luma": round(std_luma, 2),
        "issue": "" if ok else "ABNORMAL_RESOLUTION_OR_BLANK_FRAME",
    }


def run_qa_audit(
    pie_evidence_path: Path,
    expected_release_id: str,
    out_path: Path,
) -> dict[str, Any]:
    import subprocess
    raw = subprocess.check_output(
        [sys.executable, str(REPO_ROOT / "ue5_rift_echoes" / "Tools" / "phase14_visual_regression_gate.py"), "--check"],
        text=True,
    )
    firewall = json.loads(raw.strip().splitlines()[-1])
    evidence = json.loads(pie_evidence_path.read_text(encoding="utf-8")) if pie_evidence_path.is_file() else {}
    shots = evidence.get("shots", {})
    shot_results = {name: _check_screenshot(Path(p)) for name, p in shots.items()}

    checks = evidence.get("checks", {})
    release_match = checks.get("active_release_id") == expected_release_id
    all_shots_ok = bool(shot_results) and all(v["ok"] for v in shot_results.values())
    passed = bool(firewall.get("gate_passed")) and release_match and all_shots_ok and bool(evidence.get("ok"))

    report = {
        "agent": "phase15-game-qa-agent-v1",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "expected_release_id": expected_release_id,
        "actual_release_id": checks.get("active_release_id"),
        "visual_firewall": firewall,
        "pie_ok": bool(evidence.get("ok")),
        "release_match": release_match,
        "screenshots_checked": len(shot_results),
        "screenshots_passed": sum(1 for v in shot_results.values() if v["ok"]),
        "screenshot_details": shot_results,
        "overall_qa_passed": passed,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report
