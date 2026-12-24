"""Unit tests for Phase D4.5 engineering governance, failure_cases, Harness, and OTel/Telemetry APIs."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.forge_backend.main import app  # noqa: E402


def test_d45_root_agents_md_concise_and_skills_valid() -> None:
    agents_md = REPO_ROOT / "AGENTS.md"
    assert agents_md.is_file()
    lines = agents_md.read_text(encoding="utf-8").splitlines()
    assert len(lines) <= 120, f"AGENTS.md must stay <= 120 lines, got {len(lines)}"

    for skill_rel in (
        ".agent/skills/ue5-aegisforge-guardrails/SKILL.md",
        ".agent/skills/aegisforge-visual-qa/SKILL.md",
    ):
        sp = REPO_ROOT / skill_rel
        assert sp.is_file(), f"Missing skill: {skill_rel}"
        txt = sp.read_text(encoding="utf-8")
        assert txt.startswith("---"), f"Missing YAML frontmatter in {skill_rel}"
        assert "name:" in txt and "description:" in txt and "license:" in txt


def test_d45_failure_cases_structured_and_complete() -> None:
    cases_path = REPO_ROOT / "failure_cases" / "cases.json"
    assert cases_path.is_file()
    data = json.loads(cases_path.read_text(encoding="utf-8"))
    assert data["total_cases"] >= 6 and len(data["cases"]) == data["total_cases"]
    required_keys = {
        "case_id", "category", "symptom", "root_cause",
        "deterministic_guard_or_fix", "before_after_metric", "evidence_path", "doc_path",
    }
    for item in data["cases"]:
        assert required_keys.issubset(item.keys())
        assert (REPO_ROOT / item["doc_path"]).is_file()


def test_d45_run_guarded_cmd_wrapper_pass_and_fail_output() -> None:
    wrapper = REPO_ROOT / "scripts" / "run_guarded_cmd.py"
    ok = subprocess.run(
        [sys.executable, str(wrapper), "--tag", "unit_ok", "--", sys.executable, "-c", "print('10 passed in 0.01s')"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert ok.returncode == 0
    assert "STATUS=PASS" in ok.stdout and "LOG_PATH=" in ok.stdout
    assert len([ln for ln in ok.stdout.splitlines() if ln.strip()]) == 3

    bad = subprocess.run(
        [sys.executable, str(wrapper), "--tag", "unit_fail", "--", sys.executable, "-c", "import sys; print('ERROR: synthetic'); sys.exit(2)"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert bad.returncode == 2
    assert "STATUS=FAIL" in bad.stdout and "TAIL_30_LINES:" in bad.stdout


def test_d45_telemetry_failure_cases_pass_k_and_otel_endpoints() -> None:
    client = TestClient(app)

    r_fc = client.get("/api/telemetry/failure-cases")
    assert r_fc.status_code == 200
    fc_body = r_fc.json()
    assert fc_body["available"] is True and fc_body["total_cases"] >= 6

    r_pk = client.get("/api/telemetry/pass-k")
    assert r_pk.status_code == 200
    assert "available" in r_pk.json()

    r_otel = client.get("/api/telemetry/export/otel?limit=50")
    assert r_otel.status_code == 200
    otel = r_otel.json()
    assert otel["langfuse_compatible"] is True
    assert otel["schema"] == "opentelemetry.proto.trace.v1.TracesData"
    spans = otel["resourceSpans"][0]["scopeSpans"][0]["spans"]
    assert isinstance(spans, list) and len(spans) > 0


def test_d45_packaging_audit_and_portable_launcher_no_hardcoded_repo_path() -> None:
    bat = (REPO_ROOT / "dist" / "Launch_WuXing_Demo.bat").read_text(encoding="utf-8")
    assert "%~dp0.." in bat
    assert "D:\\Workspace\\AegisForge" not in bat
    assert (REPO_ROOT / "scripts" / "package_win64_demo.ps1").is_file()
    assert (REPO_ROOT / "artifacts" / "phase_d4" / "packaging_audit.md").is_file()
