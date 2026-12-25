"""Phase D8 Task 3 — One-Click Post-Playtest Full-Site Verification & Green-Flip Automation.

Once >= 3 real human Think-Aloud playtest sessions are recorded into
`docs/playtest/playtest_sessions.json` via `scripts/record_playtest.py`,
run:
    python scripts/finalize_after_playtest.py

This script deterministically:
  1. Validates real playtest count `n >= 3` (safely exits without fabricating data if `< 3`).
  2. Aggregates real human scores (avg game feel, boss clarity, replay rate %, avg max layer, quotes)
     into `artifacts/phase_d8/playtest_verified_summary.json` & `.md`.
  3. Updates `README.md` top Human Playtest badge from orange `NOT_VERIFIED` to green
     `VERIFIED (n={n} · Replay {rate}%)` and refreshes Section 五 playtest summary.
  4. Re-runs `scripts/verify_monitor_playwright.py` (spawns & cleanly tears down temp uvicorn :8765)
     so all 4 Brain Monitor screenshots capture the live green `HUMAN_PLAYTESTED: VERIFIED` badge.
  5. Re-runs `scripts/repo_release_audit.py`, `scripts/check_github_push_ready.py`, and locks
     both `.umap` SHA-256 hashes against zero drift.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PLAYTEST_FILE = REPO_ROOT / "docs" / "playtest" / "playtest_sessions.json"
DEFAULT_README_FILE = REPO_ROOT / "README.md"
DEFAULT_OUT_DIR = REPO_ROOT / "artifacts" / "phase_d8"

EXPECTED_MAP_HASHES: dict[str, str] = {
    "ue5_rift_echoes/Content/RiftTable/Maps/L_LanruoCourtyard_VS.umap": (
        "576e57e18cce6ba05672dbb6a31baa669bc9883092abfadb48b057bc8905760e"
    ),
    "ue5_rift_echoes/Content/RiftTable/Maps/L_RiftTable_Main.umap": (
        "8a9f9eb12f493a6e77401829dad716bddf74c67fc8d321773cd9de5aa7ffdf4f"
    ),
}

BADGE_PATTERN = re.compile(
    r"!\[Playtest\]\(https://img\.shields\.io/badge/Human%20Playtest-[^)]+\)"
)
SECTION_BULLET_PATTERN = re.compile(
    r"^- \*\*`HUMAN_PLAYTESTED = [^`]+`\*\*：.*$",
    re.MULTILINE,
)


class InsufficientPlaytestError(RuntimeError):
    """Raised cleanly when fewer than `min_sessions` real human playtests exist."""


def summarize_playtest_sessions(
    playtest_file: Path = DEFAULT_PLAYTEST_FILE,
    min_sessions: int = 3,
) -> dict[str, Any]:
    if not playtest_file.is_file():
        raise InsufficientPlaytestError(
            f"Playtest file not found: {playtest_file}. Need {min_sessions} real sessions "
            f"(record via `python scripts/record_playtest.py`)."
        )
    raw = json.loads(playtest_file.read_text(encoding="utf-8"))
    sessions = list(raw.get("sessions") or [])
    n = len(sessions)
    if n < min_sessions:
        missing = min_sessions - n
        raise InsufficientPlaytestError(
            f"当前仅录入 {n} 份真人试玩记录，距翻绿最低门槛（{min_sessions} 份）还差 {missing} 份。"
            "请先使用 `python scripts/record_playtest.py` 录入真实玩家体验后再执行本脚本（严禁伪造数据）。"
        )

    avg_feel = round(sum(float(s.get("game_feel_score", 0)) for s in sessions) / n, 2)
    avg_boss = round(sum(float(s.get("boss_clarity_score", 0)) for s in sessions) / n, 2)
    avg_layer = round(sum(float(s.get("max_layer_reached", 0)) for s in sessions) / n, 2)
    replay_yes = sum(1 for s in sessions if bool(s.get("would_replay")))
    replay_rate_pct = round(replay_yes / n * 100.0, 1)
    notes = [
        {
            "player_id": str(s.get("player_id", f"P{idx+1:02d}")),
            "max_layer_reached": int(s.get("max_layer_reached", 0)),
            "game_feel_score": int(s.get("game_feel_score", 0)),
            "boss_clarity_score": int(s.get("boss_clarity_score", 0)),
            "would_replay": bool(s.get("would_replay")),
            "notes": str(s.get("notes", "")).strip(),
        }
        for idx, s in enumerate(sessions)
    ]
    return {
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "status": f"VERIFIED (n={n})",
        "sessions_count": n,
        "avg_game_feel_score": avg_feel,
        "avg_boss_clarity_score": avg_boss,
        "replay_yes_count": replay_yes,
        "replay_rate_pct": replay_rate_pct,
        "avg_max_layer_reached": avg_layer,
        "feedback_excerpts": notes,
    }


def write_playtest_summary(summary: dict[str, Any], out_dir: Path = DEFAULT_OUT_DIR) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    out_json = out_dir / "playtest_verified_summary.json"
    out_md = out_dir / "playtest_verified_summary.md"
    out_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    md = [
        "# AegisForge 真人试玩验收汇总报告",
        "",
        f"- **状态**: **`{summary['status']}`** | **生成时间**: `{summary['generated_at_utc']}`",
        "",
        "| 指标 | 实测值 |",
        "| :--- | :---: |",
        f"| 真实玩家样本数 (`n`) | **`{summary['sessions_count']}`** |",
        f"| 平均打击与操作手感分 (1–5) | **`{summary['avg_game_feel_score']}`** |",
        f"| Boss 机制清晰度均分 (1–5) | **`{summary['avg_boss_clarity_score']}`** |",
        f"| 愿意再开一局率 (`Replay Rate`) | **`{summary['replay_rate_pct']}%`** (`{summary['replay_yes_count']}/{summary['sessions_count']}`) |",
        f"| 平均最高通关层数 | **`{summary['avg_max_layer_reached']}`** |",
        "",
        "## 玩家原声反馈摘录",
        "",
        "| 玩家 | 最高层数 | 手感分 | Boss 清晰度 | 再开局 | 反馈摘要 |",
        "| :---: | :---: | :---: | :---: | :---: | :--- |",
        *[
            f"| `{e['player_id']}` | {e['max_layer_reached']} | {e['game_feel_score']}/5 | {e['boss_clarity_score']}/5 | {'是' if e['would_replay'] else '否'} | {e['notes'] or '—'} |"
            for e in summary["feedback_excerpts"]
        ],
    ]
    out_md.write_text("\n".join(md) + "\n", encoding="utf-8")
    return out_json, out_md


def update_readme_playtest_status(readme_path: Path, summary: dict[str, Any]) -> bool:
    """Flips README.md Human Playtest badge & Section 五 summary to verified green status."""
    orig = readme_path.read_text(encoding="utf-8")
    n = summary["sessions_count"]
    rate = f"{summary['replay_rate_pct']:.0f}" if float(summary["replay_rate_pct"]).is_integer() else f"{summary['replay_rate_pct']:.1f}"
    new_badge = (
        f"![Playtest](https://img.shields.io/badge/Human%20Playtest-"
        f"VERIFIED%20(n%3D{n}%20%C2%B7%20Replay%20{rate}%25)-2DA44E)"
    )
    updated, badge_subs = BADGE_PATTERN.subn(new_badge, orig, count=1)

    new_bullet = (
        f"- **`HUMAN_PLAYTESTED = VERIFIED (n={n})`**"
        f"：已完成 {n} 人实机试玩盲测，平均手感 **`{summary['avg_game_feel_score']}/5`**、"
        f"Boss 清晰度 **`{summary['avg_boss_clarity_score']}/5`**、"
        f"再开局率 **`{summary['replay_rate_pct']}%`**、平均推进 **`{summary['avg_max_layer_reached']}` 层**"
        "（详见 [`artifacts/phase_d8/playtest_verified_summary.md`](artifacts/phase_d8/playtest_verified_summary.md)）。"
    )
    updated, bullet_subs = SECTION_BULLET_PATTERN.subn(new_bullet, updated, count=1)
    if updated != orig:
        readme_path.write_text(updated, encoding="utf-8")
    return (badge_subs >= 1) and (bullet_subs >= 1)


def verify_map_hashes(repo_root: Path = REPO_ROOT) -> dict[str, Any]:
    checks: dict[str, Any] = {}
    all_ok = True
    for rel, expected in EXPECTED_MAP_HASHES.items():
        p = repo_root / rel
        actual = hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "MISSING"
        ok = actual == expected
        all_ok = all_ok and ok
        checks[rel] = {"expected": expected, "actual": actual, "zero_drift": ok}
    return {"all_zero_drift": all_ok, "maps": checks}


def _run_step(cmd: list[str], cwd: Path) -> dict[str, Any]:
    res = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, check=False, timeout=180)
    return {
        "cmd": " ".join(cmd),
        "returncode": res.returncode,
        "tail": (res.stdout + "\n" + res.stderr).strip()[-600:],
    }


def finalize_after_playtest(
    *,
    playtest_file: Path = DEFAULT_PLAYTEST_FILE,
    readme_path: Path = DEFAULT_README_FILE,
    out_dir: Path = DEFAULT_OUT_DIR,
    repo_root: Path = REPO_ROOT,
    dry_run: bool = False,
    skip_playwright: bool = False,
    min_sessions: int = 3,
) -> dict[str, Any]:
    summary = summarize_playtest_sessions(playtest_file=playtest_file, min_sessions=min_sessions)
    result: dict[str, Any] = {
        "dry_run": dry_run,
        "playtest_summary": summary,
        "readme_updated": False,
        "steps": {},
    }
    if dry_run:
        return result

    out_json, out_md = write_playtest_summary(summary, out_dir=out_dir)
    result["summary_json"] = str(out_json)
    result["summary_md"] = str(out_md)
    result["readme_updated"] = update_readme_playtest_status(readme_path, summary)

    if not skip_playwright:
        result["steps"]["playwright_monitor"] = _run_step(
            [sys.executable, "scripts/verify_monitor_playwright.py", "--out-dir", "artifacts/phase_d5"],
            cwd=repo_root,
        )
    result["steps"]["repo_release_audit"] = _run_step(
        [sys.executable, "scripts/repo_release_audit.py"],
        cwd=repo_root,
    )
    result["steps"]["github_push_audit"] = _run_step(
        [sys.executable, "scripts/check_github_push_ready.py"],
        cwd=repo_root,
    )
    result["map_zero_drift"] = verify_map_hashes(repo_root)
    result["all_green"] = (
        result["readme_updated"]
        and result["map_zero_drift"]["all_zero_drift"]
        and all(s["returncode"] == 0 for s in result["steps"].values())
    )
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description="One-click green-flip finalizer after >= 3 real human playtests.")
    ap.add_argument("--dry-run", action="store_true", help="Validate playtest count & preview without mutating repo files.")
    ap.add_argument("--skip-playwright", action="store_true", help="Skip Playwright monitor re-capture.")
    ap.add_argument("--playtest-file", type=Path, default=DEFAULT_PLAYTEST_FILE)
    ap.add_argument("--readme", type=Path, default=DEFAULT_README_FILE)
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = ap.parse_args()

    try:
        res = finalize_after_playtest(
            playtest_file=args.playtest_file,
            readme_path=args.readme,
            out_dir=args.out_dir,
            dry_run=args.dry_run,
            skip_playwright=args.skip_playwright,
        )
    except InsufficientPlaytestError as exc:
        print(f"[BLOCKED · HUMAN_PLAYTESTED=NOT_VERIFIED] {exc}")
        raise SystemExit(2)

    print(json.dumps(res, ensure_ascii=False, indent=2))
    if not args.dry_run and not res.get("all_green"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
