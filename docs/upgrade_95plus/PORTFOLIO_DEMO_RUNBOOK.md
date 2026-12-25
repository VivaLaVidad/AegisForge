# AegisForge 现场演示手册（Portfolio Demo Runbook · 5–8 分钟）

> **设计目标**：让面试官在 5–8 分钟内亲眼看到“可运行的统一闭环 Harness + 故障拦截/回滚 + 真实分层评测 + UE 5.9 实机游戏闭环”，并具备零网络/无 UE 时的无缝降级预案。

---

## 一、演示前 30 秒检查清单

1. 确认当前工作目录：`D:\Workspace\AegisForge`（或任意克隆了本仓的 Python 3.12 环境）。
2. 确认无残留占显存或占端口进程（`UnrealEditor.exe`、`uvicorn :8765` 均为 0）。
3. 确认无需消耗付费 API 额度即可跑完全部离线确定性闭环演示（`--provider fake_deterministic`，显式标注 `provider_mode="fake_deterministic"`，现场诚实告知面试官离线演示用确定性桩，历史真实云端 Trace 在 `artifacts/phase_d4/pass_k_traces.jsonl` 可查）。

---

## 二、标准 6 分钟现场演示脚本（四幕式）

### 第一幕（0:00–1:30）：1 条命令跑通统一 Harness 平衡闭环 + UE 5.9 加载校验 + 确定性回滚
**执行命令**：
```powershell
Set-Location D:\Workspace\AegisForge
python scripts/run_unified_balance_loop.py --output-dir artifacts/phase_d9_unified_loop --verify-rollback
```
**现场讲解要点**：
- 指出控制台实时输出的 JSON：`provider_mode="fake_deterministic"`（诚实区分离线桩与真云端）、`attempts=1`、`crn_before` vs `crn_after`（直调真实共享战斗核 `resolver.py` + `sword_forge.py`）、`ue5_loader_verified=true`（纯 stdlib `RuntimeContentRegistry` 验证 SHA-256 与 Schema）、`rollback_verification.ok=true`（`switch_type="ROLLBACK"`）。
- 打开产物 `artifacts/phase_d9_unified_loop/latest_unified_loop_summary.json` 与 `traces/unified_run_*.json`，展示每步状态、HITL 审批轨迹与正式 `data/releases/active_release.json` 零污染。

### 第二幕（1:30–3:00）：11 项端到端故障注入与崩溃恢复实测
**执行命令**：
```powershell
python -m pytest tests/test_95plus_unified_balance_loop.py -v
```
**现场讲解要点（挑 3 个最有面试穿透力的用例解释）**：
1. `test_95p_04_invalid_parameter_and_infinite_loop_rejected`：0 费抽牌回能无限循环补丁与 Boss 99999 血量越界补丁被确定性护栏直接拦截（`REJECTED_INFINITE_LOOP_RISK` / `REJECTED_OUT_OF_RANGE`）。
2. `test_95p_07_crash_after_approval_unknown_reconciliation`：审批通过后执行中途崩溃，checkpoint 持久化为 `UNKNOWN_PENDING_RECONCILIATION`，进程重启后盲目重试直接抛 `ReconciliationRequiredError`，必须人工对账收敛。
3. `test_95p_09_stale_lock_recovery_vs_live_pid_exclusion`：死进程且超时陈旧锁自动清理恢复，而活进程持锁仍严格阻断并发写入。

### 第三幕（3:00–4:30）：真实云端 `qwen3.7-plus` 分层评测与 Brain Monitor 看板
**执行命令（可选启动本地看板，或直接打开录屏）**：
```powershell
# 方式 A：实时启动 Brain Monitor（1 秒就绪）
python -m uvicorn apps.forge_backend.main:app --host 127.0.0.1 --port 8765 --lifespan off
# 浏览器打开：http://127.0.0.1:8765/monitor
```
**现场讲解要点**：
- 展示 `Quality Gates` 与 `Game Balance & Fun` 视图，主动解释 **为什么拆层**（真实云端 `qwen3.7-plus` `8×3=24` 次：`Attempt-1 45.8% → Pass@3 87.5%`，严格 `pass^3 = 75.0%`，`0/24` 非法逃逸；确定性 Harness 层 `32/32`；绝不混成 100%）。
- 展示 `Failure Cases`（`FC-001..FC-010`），重点讲 1 个真实事故（如 `FC-006` 剑胚四相数值膨胀导致 400 局 CRN 侦测 Expert 98% 胜率与 100% 满血见 Boss，随后回调至 `2%→28%→84%`）。

### 第四幕（4:30–6:00）：UE 5.9 实机游戏闭环与资产校验工具链
**优先展示（零环境风险，高流畅度）**：
- 直接播放仓库内置 720p H.264 压缩实机演示：`artifacts/phase_d8/demos/demo_ue5_live_gameplay.mp4`（`21.66 MB`）与 `demo_brain_monitor_walkthrough.mp4`（`2.28 MB`）。
- 现场如对方想看真机，再执行 `dist\Launch_WuXing_Demo.bat` 启动 UE 5.9 `1600×900` 实机窗口（需 RTX 3060+ 本机环境，且切记勿与 `pytest` 并行抢占 6GB 显存）。
- 顺带展示 `artifacts/phase_d5/ue_asset_validation.json`（UE 5.9 AssetRegistry `60/60 PASS`）与 `artifacts/phase_d4/packaging_audit.md`（主动说明零 C++ `PythonScriptPlugin` 的 `UncookedOnly` 打包边界）。

---

## 三、降级预案（防止现场翻车）

| 突发状况 | 立即切换预案 |
| :--- | :--- |
| 面试现场无本地 UE 5.9 或显存受限 | 直接播放 GitHub / 本地 `artifacts/phase_d8/demos/demo_ue5_live_gameplay.mp4` + 展示 `artifacts/phase_d5/screenshots/d5_01..d5_07` |
| 面试现场无网络或不想现场消耗云端 API 费用 | 全程使用离线 `--provider fake_deterministic` 跑通闭环与 11 项故障测试，同时展示已落盘的真实云端 Trace `artifacts/phase_d4/pass_k_traces.jsonl` |
| 本地端口 8765 被占用 | 换端口 `--port 8766` 启动，或直接播放 `demo_brain_monitor_walkthrough.mp4` 与展示 Playwright 验收图 `artifacts/phase_d5/monitor_live_verified.png` |
