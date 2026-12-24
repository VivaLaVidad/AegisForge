"""Phase D8 Task 2 — GitHub Open-Source Push Readiness & Zero-Broken-Link Auditor.

Performs strictly read-only inspection (NEVER runs `git push` or mutates history):
  1. Enumerates all tracked & non-ignored untracked files via `git ls-files --cached --others --exclude-standard`.
  2. Lists Top 15 largest files, flags >50 MB warnings and >95 MB GitHub hard blockers.
  3. Parses all relative local links & embedded images in `README.md` and `failure_cases/README.md`,
     verifying each target both exists on disk AND is NOT ignored by `.gitignore`.
  4. Verifies `LICENSE` presence and `artifacts/phase_d7/repo_release_audit.json` cleanliness.
  5. Writes `artifacts/phase_d8/github_push_audit.json` & `.md` with ready-to-copy push/tag commands.
"""
from __future__ import annotations

import datetime
import json
import re
import subprocess
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_JSON = REPO_ROOT / "artifacts" / "phase_d8" / "github_push_audit.json"
OUT_MD = REPO_ROOT / "artifacts" / "phase_d8" / "github_push_audit.md"

WARN_BYTES = 50 * 1024 * 1024   # 50 MB GitHub warning threshold
BLOCK_BYTES = 95 * 1024 * 1024  # 95 MB GitHub hard reject redline

MD_LINK_RE = re.compile(r"(!?)\[[^\]]*\]\(([^)]+)\)")


def _git_candidate_files(repo_root: Path) -> list[str]:
    res = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    seen: set[str] = set()
    out: list[str] = []
    for line in res.stdout.splitlines():
        rel = line.strip().replace("\\", "/")
        if rel and rel not in seen:
            seen.add(rel)
            out.append(rel)
    return out


def _is_git_ignored(repo_root: Path, rel_posix: str) -> bool:
    res = subprocess.run(
        ["git", "check-ignore", "-q", rel_posix],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    return res.returncode == 0


def _audit_markdown_links(repo_root: Path, md_rel_paths: tuple[str, ...]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for md_rel in md_rel_paths:
        md_file = repo_root / md_rel
        if not md_file.is_file():
            records.append({
                "source_md": md_rel,
                "target": md_rel,
                "is_image": False,
                "exists": False,
                "git_ignored": False,
                "ok": False,
            })
            continue
        text = md_file.read_text(encoding="utf-8")
        for m in MD_LINK_RE.finditer(text):
            is_img = m.group(1) == "!"
            raw_target = m.group(2).strip().split()[0].strip("<>")
            if raw_target.startswith(("http://", "https://", "#", "mailto:", "file://")):
                continue
            clean_target = raw_target.split("#", 1)[0].split("?", 1)[0]
            if not clean_target:
                continue
            resolved = (md_file.parent / clean_target).resolve()
            exists = resolved.exists()
            try:
                rel_posix = resolved.relative_to(repo_root.resolve()).as_posix()
            except ValueError:
                rel_posix = clean_target
            ignored = _is_git_ignored(repo_root, rel_posix) if exists else False
            records.append({
                "source_md": md_rel,
                "target": raw_target,
                "resolved_rel": rel_posix,
                "is_image": is_img,
                "exists": exists,
                "git_ignored": ignored,
                "ok": exists and (not ignored),
            })
    return records


def run_github_push_audit(
    repo_root: Path = REPO_ROOT,
    out_json: Path = OUT_JSON,
    out_md: Path = OUT_MD,
) -> dict[str, Any]:
    candidates = _git_candidate_files(repo_root)
    sized: list[dict[str, Any]] = []
    for rel in candidates:
        p = repo_root / rel
        if not p.is_file():
            continue
        sz = p.stat().st_size
        sized.append({
            "path": rel,
            "size_bytes": sz,
            "size_mb": round(sz / (1024 * 1024), 3),
        })
    sized.sort(key=lambda x: x["size_bytes"], reverse=True)
    top15 = sized[:15]
    gt50 = [x for x in sized if x["size_bytes"] > WARN_BYTES]
    gt95 = [x for x in sized if x["size_bytes"] > BLOCK_BYTES]

    links = _audit_markdown_links(repo_root, ("README.md", "failure_cases/README.md"))
    broken_links = [r for r in links if not r["exists"]]
    ignored_links = [r for r in links if r["exists"] and r["git_ignored"]]

    license_exists = (repo_root / "LICENSE").is_file()
    rel_audit_p = repo_root / "artifacts" / "phase_d7" / "repo_release_audit.json"
    rel_audit = json.loads(rel_audit_p.read_text(encoding="utf-8")) if rel_audit_p.is_file() else {}
    sanitization_clean = bool(rel_audit.get("all_clean"))

    all_ready = (
        len(gt95) == 0
        and len(broken_links) == 0
        and len(ignored_links) == 0
        and license_exists
        and sanitization_clean
    )

    report = {
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "total_push_candidate_files": len(sized),
        "total_size_mb": round(sum(x["size_bytes"] for x in sized) / (1024 * 1024), 2),
        "top15_largest_files": top15,
        "gt50mb_warning_count": len(gt50),
        "gt50mb_warnings": gt50,
        "gt95mb_blocker_count": len(gt95),
        "gt95mb_blockers": gt95,
        "markdown_links_checked": len(links),
        "markdown_images_checked": sum(1 for r in links if r["is_image"]),
        "broken_links_count": len(broken_links),
        "broken_links": broken_links,
        "ignored_links_count": len(ignored_links),
        "ignored_links": ignored_links,
        "license_exists": license_exists,
        "sanitization_clean": sanitization_clean,
        "all_ready": all_ready,
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    md = [
        "# AegisForge GitHub 开源推仓预检与零裂图审计报告",
        "",
        f"- **审计时间**: `{report['generated_at_utc']}` | **待推仓/已跟踪文件总数**: `{report['total_push_candidate_files']}`（总计 `{report['total_size_mb']} MB`）",
        f"- **总体裁决**: **`{'PASS · 可安全公开推送至 GitHub' if all_ready else 'FAIL · 存在阻断项'}`**",
        "",
        "## 一、核心红线核查表",
        "",
        "| 核查项 | 实测结果 | 红线标准 | 状态 |",
        "| :--- | :---: | :---: | :---: |",
        f"| `> 95 MB` GitHub 拒推大文件 | **`{len(gt95)}`** | `0` | {'PASS' if len(gt95) == 0 else 'FAIL'} |",
        f"| `> 50 MB` GitHub 警告大文件 | **`{len(gt50)}`** | 提示关注 | {'PASS' if len(gt50) == 0 else 'WARN'} |",
        f"| `README.md` & `failure_cases/README.md` 本地链接/图片检查 | **`{len(links)}`** 条（图片 `{report['markdown_images_checked']}` 张） | 全部存在 | {'PASS' if len(broken_links) == 0 else 'FAIL'} |",
        f"| 死链/缺失文件数 | **`{len(broken_links)}`** | `0` | {'PASS' if len(broken_links) == 0 else 'FAIL'} |",
        f"| 被 `.gitignore` 误屏蔽的首页图片/链接 | **`{len(ignored_links)}`** | `0` | {'PASS' if len(ignored_links) == 0 else 'FAIL'} |",
        f"| 根目录 `LICENSE` (MIT + 资产版权声明) | **`{license_exists}`** | `True` | {'PASS' if license_exists else 'FAIL'} |",
        f"| 仓库脱敏审计 (`repo_release_audit.json`) | **`{sanitization_clean}`** | `True` | {'PASS' if sanitization_clean else 'FAIL'} |",
        "",
        "## 二、仓库体积 Top 15 文件清单",
        "",
        "| 排名 | 体积 (MB) | 路径 |",
        "| :---: | :---: | :--- |",
        *[f"| {i} | `{f['size_mb']:.3f}` | `{f['path']}` |" for i, f in enumerate(top15, start=1)],
    ]

    if broken_links or ignored_links:
        md.extend(["", "## 发现的死链或被忽略链接"])
        for b in broken_links:
            md.append(f"- [BROKEN] `{b['source_md']}` -> `{b['target']}`")
        for ig in ignored_links:
            md.append(f"- [GIT_IGNORED] `{ig['source_md']}` -> `{ig['target']}` (`{ig['resolved_rel']}`)")

    md.extend([
        "",
        "## 三、只读人工安全推仓与封版打标命令单（绝不自动执行）",
        "",
        "```powershell",
        "# 1. 复核工作区状态（确认无 .env、临时日志或意外脏文件）",
        "git status --short",
        "",
        "# 2. 分组暂存核心工程、文档与验证产物",
        "git add LICENSE README.md .gitignore",
        "git add apps/forge_harness/ apps/forge_backend/ scripts/ tests/",
        "git add docs/ failure_cases/ pipelines/ config/",
        "git add artifacts/phase_d5/ artifacts/phase_d7/ artifacts/phase_d8/",
        "",
        "# 3. 核对暂存清单后提交封版 commit",
        "git diff --cached --stat",
        'git commit -m "feat(release): seal AegisForge v1.0.0-portfolio (UE5.9 Zero-C++ + Harness + 40-task GameBench + 10/10 Security)"',
        "",
        "# 4. 打作品集里程碑 Annotated Tag 并推送（请先核对 remote URL）",
        'git tag -a v1.0.0-portfolio -m "AegisForge v1.0.0 Portfolio Release — UE 5.9 WuXing Sword Forge + Agent Harness"',
        "git remote -v",
        "git push origin HEAD",
        "git push origin v1.0.0-portfolio",
        "```",
    ])
    out_md.write_text("\n".join(md) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = run_github_push_audit()
    print(json.dumps({
        "total_push_candidate_files": rep["total_push_candidate_files"],
        "total_size_mb": rep["total_size_mb"],
        "gt50mb_warning_count": rep["gt50mb_warning_count"],
        "gt95mb_blocker_count": rep["gt95mb_blocker_count"],
        "markdown_links_checked": rep["markdown_links_checked"],
        "markdown_images_checked": rep["markdown_images_checked"],
        "broken_links_count": rep["broken_links_count"],
        "ignored_links_count": rep["ignored_links_count"],
        "license_exists": rep["license_exists"],
        "sanitization_clean": rep["sanitization_clean"],
        "all_ready": rep["all_ready"],
    }, ensure_ascii=False, indent=2))
    if not rep["all_ready"]:
        raise SystemExit(1)
