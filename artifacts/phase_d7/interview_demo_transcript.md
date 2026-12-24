# AegisForge 12 分钟技术终面「一键现场演示」实跑战报

- **执行命令**: `python scripts/demo_e2e_interview_loop.py`
- **运行时间**: `2026-12-24T12:08:47.789100+00:00` | **端到端耗时**: **`3150.0 ms`**
- **最终状态**: **`PASS (0 主干污染 · 100% 确定性拦截与自愈闭环)`**
- **OTel / Langfuse Span**: [`artifacts/phase_d7/interview_demo_otel_span.json`](interview_demo_otel_span.json)

| 时刻 (ms) | 状态 | 演示环节 | 实测输出 |
| :---: | :---: | :--- | :--- |
| `2713.1` | **OK** | Act 1 · Worktree + Lockfile | Acquired lock & spawned isolated worktree branch `aegis-wt_20261224_120844_1d9631` |
| `2713.2` | **BLOCKED** | Act 2A · Bad Balance Patch | SEC-09 / BLOCKED_NEGATIVE_COST_PATCH: Rejected negative card cost (-1) violating Static Gate #4 (OUT_OF_RANGE). |
| `2714.8` | **BLOCKED** | Act 2B · Defective White-Halo PNG | Zero-LLM QA caught ['ALPHA_WHITE_HALO:1.000>0.18'] |
| `2820.0` | **PASS** | Act 3A · Self-Heal & Clean Asset | Routed L2_MAIN (qwen3.7-plus, $0.00045); patch ALLOWED; T_UI_Map_ScrollBackdrop QA PASS (halo=0.0) |
| `2820.1` | **PASS** | Act 3B · Fast Kernel Regression | Deterministic Sword-Forge check passed (enm_hp=35, burn=3, intent=27%) |
| `2831.1` | **APPROVED** | Act 4 · HITL Gate 2 & Isolated Write | Unapproved merge blocked -> Human approved GATE_2_BRANCH_MERGE -> Read-before-Write succeeded inside worktree |
| `3149.5` | **CLEAN** | Act 5 · OTel Export & Cleanup | Temporary worktree destroyed (main workspace 0 pollution); OTel span exported to interview_demo_otel_span.json |
