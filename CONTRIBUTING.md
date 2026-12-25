# Contributing to AegisForge

Thank you for reviewing or contributing to **AegisForge (`v1.2.0-verified`)**! Because this repository serves as a deterministic AI Agent R&D Toolchain and UE 5.9 automated evaluation baseline, all changes follow Fail-Closed engineering rules.

## 1. Local Environment & One-Command Regression

```powershell
python -m pip install --upgrade pip
pip install -e ".[dev]"
python -m pytest tests/ -q --tb=short
```

## 2. Core Engineering Rules

1. **Isolated Worktree Mutations**: Experimental or agent-generated changes must run inside isolated `git worktree` sandboxes (`WorktreeTransaction`) rather than mutating `main` directly (`SEC-02`).
2. **Repo-Relative Portability**: Always resolve paths from `Path(__file__).resolve().parents[N]`; never commit machine-specific absolute paths or `.env` files.
3. **Single-Source Combat & Telemetry Parity**: Keep `apps/liaozhai_combat_kernel/` free of UE-editor-only imports so headless 400-run Paired CRN simulations and UE 5.9 `1600×900` PIE runs execute identical combat math (`FC-003`).
4. **Postmortem-Driven Tests**: Every production/engine bug fix should add a permanent regression test and, for cross-layer defects, a structured postmortem entry under `failure_cases/`.
