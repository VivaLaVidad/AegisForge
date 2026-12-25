# AegisForge 封版里程碑进度（v1.0.0-portfolio）

> 早期 Week 1–4（2026-12-13）开发存档已归档至 [`docs/archive/PROGRESS_V3_WEEK4_20261213.md`](docs/archive/PROGRESS_V3_WEEK4_20261213.md)。

## 一、已验收核心成果（严格对齐单一真相源）

- **全量自动化回归**：**`387 passed, 0 failed`**（通过 `scripts/run_guarded_cmd.py` 托管执行）
- **确定性 Agent Harness 与安全红队（`apps/forge_harness/`）**：
  - Git Worktree 事务隔离 + `.aegisforge.lock` 互斥锁 + Read-before-Write SHA-256 快照 + UE 5.9 `GameThreadSerialQueue` + 3 道 HITL 硬审批门禁
  - 10 类设计越权安全红队测试集 **`10/10 (100.0%)`** 拦截（`artifacts/phase_d7/security_redteam_report.json`）
  - 三级模型路由（70/25/5）+ `$0.50` 单任务硬熔断：基于 24 次真实云端 Token Profile 的 100 步成本消融模拟估算降本 **`89.9%`**（`artifacts/phase_d7/model_routing_ablation.json`）
- **分层 `AegisForge-GameBench v1.0`（40 题 × 14 维，严格拆层）**：
  - **Real Cloud LLM Layer**（`qwen3.7-plus`, `is_mock=false`, 8 题 × 3 轮 = 24 次真调用）：`Attempt-1 Pass@1 = 45.8%` → `Reflexion Pass@3 = 87.5%` → 严格 **`pass^3 = 75.0% (6/8)`**，非法逃逸 **`0/24 (0.0%)`**，真实单任务均耗 `¥0.00776` (`$0.00107`)
  - **Deterministic Harness & QA Layer**：**`32/32 (100.0%)`**（含 `60/60` UE 5.9 AssetRegistry 资产校验、`57/57` 零 LLM 程序化贴图质检、`12/12` 合成视觉故障 SSIM 检出）
- **UE 5.9 可玩垂直切片与 400 局 CRN 平衡**：
  - 实装「剑胚四相（4 槽 × 5 剑魄）」、黑山老妖锁槽、10 层《兰若降妖堪舆图》与统一卡牌渲染器；RTX 3060 6GB 下 `1600×903` PIE 12.75s 短时采样稳态 **`59.57 FPS`**（`P95 17.42 ms`）、峰值显存 **`1,008 MB`**（净增 `826 MB`）、`REAL_RUNTIME_ERROR = 0`
  - 400 局（8 策略 × 50 共享种子）CRN 仿真技能梯度 `random 2% → basic 28% → expert 84%`，`H_norm = 0.8785`，`OrderGap = 0.2207`，`Expert CBR = 0.381`
- **可观测与排障沉淀**：Brain Monitor 6 视图实时看板（Playwright 4 视图复验全绿，支持 OpenTelemetry / Langfuse 导出 `141` Spans）+ **10 起真实工程故障复盘（`failure_cases/FC-001`..`FC-010`）** + 商业版权合规审计表（`docs/ASSET_COPYRIGHT_COMPLIANCE.md`）。

## 二、当前透明边界（待真实人工完成，绝不造假）

1. **`HUMAN_PLAYTESTED = NOT_VERIFIED`**：当前真人试玩样本 `n = 0`（`docs/playtest/playtest_sessions.json`）；完成 `>= 3` 名外部真实玩家试玩并录入后，执行 `python scripts/finalize_after_playtest.py` 即可自动翻绿。
2. **90 秒实机分屏演示视频**：请参考 `docs/interview_kit/DEMO_90S_AND_12MIN_RUNBOOK.md` 完成实机录屏。
3. **Win64 独立 Shipping `.exe`**：零 C++ 模式下 `PythonScriptPlugin` 为 `UncookedOnly`，当前通过 `dist/Launch_WuXing_Demo.bat` 提供 16:9 实机启动交付（详见 `artifacts/phase_d4/packaging_audit.md`）。
