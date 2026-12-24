"""Deterministic Context-Offloading Command Wrapper (Phase D4.5 Agent Harness).

Executes long-output commands (pytest, PIE verification, cloud evals), saves complete
stdout+stderr to `artifacts/logs/<timestamp>_<tag>.log`, and emits minimal structured
output to keep agent context windows clean:
- On PASS (exit 0): 3-line structured summary (STATUS=PASS, duration, key counts, log path).
- On FAIL (exit != 0): STATUS=FAIL, extracted error keywords, and last 30 lines of output.
"""
from __future__ import annotations

import argparse
import datetime
import re
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = REPO_ROOT / "artifacts" / "logs"

SUMMARY_PATTERNS = [
    re.compile(r"\d+\s+passed.*"),
    re.compile(r"TOTAL_BAKED=\d+.*"),
    re.compile(r"UE_EXIT=\d+.*"),
    re.compile(r"pass_pow_3_rate.*"),
    re.compile(r"all_checks_passed.*"),
]
ERROR_PATTERNS = re.compile(
    r"(FAILED\s|ERROR\b|AssertionError|Traceback|REAL_RUNTIME_ERROR|LogScript:\s*Error|Exception:)",
    re.IGNORECASE,
)


def extract_key_summary(lines: list[str]) -> str:
    hits: list[str] = []
    for ln in reversed(lines):
        s = ln.strip()
        if not s:
            continue
        for pat in SUMMARY_PATTERNS:
            if pat.search(s):
                hits.append(s[:160])
                break
        if len(hits) >= 2:
            break
    if hits:
        return " | ".join(reversed(hits))
    for ln in reversed(lines):
        if ln.strip():
            return ln.strip()[:160]
    return "no output"


def run_guarded(cmd: list[str], tag: str, cwd: Path | None = None) -> int:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_tag = re.sub(r"[^A-Za-z0-9_-]+", "_", tag).strip("_") or "cmd"
    log_path = LOG_DIR / f"{ts}_{safe_tag}.log"

    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd,
        cwd=str(cwd or REPO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    elapsed = round(time.perf_counter() - t0, 2)
    output = proc.stdout or ""
    log_path.write_text(output, encoding="utf-8")
    lines = output.splitlines()

    if proc.returncode == 0:
        key_summary = extract_key_summary(lines)
        print(f"STATUS=PASS exit_code=0 duration_sec={elapsed} lines={len(lines)}")
        print(f"SUMMARY={key_summary}")
        print(f"LOG_PATH={log_path}")
        return 0

    err_hits = [ln.strip()[:160] for ln in lines if ERROR_PATTERNS.search(ln)][:10]
    print(f"STATUS=FAIL exit_code={proc.returncode} duration_sec={elapsed} lines={len(lines)}")
    print(f"LOG_PATH={log_path}")
    if err_hits:
        print("ERROR_KEYWORDS:")
        for eh in err_hits:
            print(f"  - {eh}")
    print("TAIL_30_LINES:")
    for ln in lines[-30:]:
        print(ln)
    return proc.returncode


def main() -> None:
    parser = argparse.ArgumentParser(description="Context-offloading guarded command runner.")
    parser.add_argument("--tag", default="run", help="Short log tag (e.g. pytest_all, eval_pass3).")
    parser.add_argument("cmd", nargs=argparse.REMAINDER, help="Command to execute (prefix with --).")
    args = parser.parse_args()

    cmd = list(args.cmd)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        parser.error("Provide a command after -- (e.g. -- python -m pytest tests/ -q)")
    raise SystemExit(run_guarded(cmd, tag=args.tag))


if __name__ == "__main__":
    main()
