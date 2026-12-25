# AegisForge 95+ 升级测试与验收报告（Test & Acceptance Report）

- **执行时间**：2026-12-25 01:15–01:18 (UTC+8)
- **执行分支**：`feat/95plus-unified-balance-loop`（基线 `8e0e044`）
- **运行环境**：Windows 11 / RTX 3060 6GB VRAM / Python 3.12.7 / pytest 8.4.2

---

## 一、全量验证结果汇总表（严格区分 PASS / FAIL / SKIPPED / NOT_RUN / BLOCKED / NOT_VERIFIED）

| 验证项 | 实际执行命令 | 退出码 | 结果状态 | 精确数据与原始产物 |
| :--- | :--- | :---: | :---: | :--- |
| **1. 新增统一闭环 11 项故障注入集成测试** | `python -m pytest tests/test_95plus_unified_balance_loop.py -v` | `0` | **PASS** | `11 passed in 2.70s`（覆盖正流程、LLM 超时、非法 JSON 自愈/失败、无限循环/越界拦截、幂等重放、HITL 驳回、审批后崩溃 `UNKNOWN` 对账、`$0.50` 熔断、死锁陈旧锁恢复 vs 活锁互斥、发布后回滚、官方 Release/`.umap` 隔离） |
| **2. 统一闭环 CLI 实跑 + 确定性回滚演练** | `python scripts/run_unified_balance_loop.py --output-dir artifacts/phase_d9_unified_loop --verify-rollback` | `0` | **PASS** | `status=PUBLISHED_VERIFIED`、`provider_mode=fake_deterministic`、`ue5_loader_verified=true`、`rollback_verification.ok=true` (`switch_type=ROLLBACK`)；产物：`artifacts/phase_d9_unified_loop/latest_unified_loop_summary.json`、`traces/unified_run_ubl_20261224_171539_73b9eb.json` |
| **3. 全仓自动化回归测试（AegisForge）** | `python scripts/run_guarded_cmd.py --tag pytest_95plus_final -- python -m pytest tests/ -q --tb=short` | `0` | **PASS** | **`398 passed, 0 failed`**（耗时 `157.14s`）；完整日志：`artifacts/logs/20261225_011539_pytest_95plus_final.log` |
| **4. 仓库开源脱敏与密钥扫描** | `python scripts/repo_release_audit.py` | `0` | **PASS** | `scanned_text_files=650`, `env_file_tracked=false`, `plaintext_secret_leaks=0`, `personal_user_path_hits=0`, `all_clean=true` |
| **5. 受保护文件与 `.umap` 零漂移核验** | `Get-FileHash ... -Algorithm SHA256` + `git diff --name-only` | `0` | **PASS** | `L_LanruoCourtyard_VS.umap` == `576E57E18CCE6BA05672DBB6A31BAA669BC9883092ABFADB48B057BC8905760E`；`L_RiftTable_Main.umap` == `8A9F9EB12F493A6E77401829DAD716BDDF74C67FC8D321773CD9DE5AA7FFDF4F`；`resolver.py` 与 `data/releases/active_release.json` 零修改；`visual-baseline-approved` 与 `backup/phase13-visual-baseline-d81a44a` 完好 |
| **6. 后台残留进程核查** | `Get-CimInstance Win32_Process` (`UnrealEditor*` / `uvicorn*8765*`) | `0` | **PASS** | `RESIDUAL_PROCS=0` |
| **7. 真实云端 LLM (`qwen3.7-plus`) 本轮复跑** | — | — | **NOT_RUN（沿用已落盘实测）** | 为节约云端额度未重复发起付费 API 调用；沿用 `bfdd805` 真实云端落盘证据 `artifacts/phase_d4/pass_k_eval_summary.json`（`8×3=24` 次：`P@1 45.8%`, `P@3 87.5%`, `pass^3 75.0%`, 逃逸 `0/24`） |
| **8. UE 5.9 实时 GUI PIE 本轮重采** | — | — | **NOT_RUN（沿用零漂移实机证据）** | 本轮未修改任何 UE 客户端代码、纹理或 `.umap`，沿用 `artifacts/phase_d5/ui_audit_report.json`（`59.57 FPS`, `1,008 MB`, 7 张 16:9 图）及 `demo_ue5_live_gameplay.mp4` |
| **9. OpsPilot PostgreSQL 集成 & 在线 LLM** | — | — | **SKIPPED (17)** | OpsPilot 保持 `c46ce52`（`328 passed` SQLite；`14` PG 集成 + `3` 在线 LLM 受控跳过，因 Docker/WSL I/O 限制） |
| **10. 外部真人试玩 (`HUMAN_PLAYTESTED`)** | — | — | **NOT_VERIFIED** | `docs/playtest/playtest_sessions.json` 为 `0` 条真人记录（4 条 `SP-001..004` 明确标注为 Synthetic） |
| **11. Win64 独立 Shipping `.exe` 打包** | — | — | **BLOCKED (Architecture Boundary)** | UE 5.9 零 C++ `PythonScriptPlugin` 为 `UncookedOnly`（已在 `packaging_audit.md` 与 `SEC-10` 明确记录） |

---

## 二、验收结论

- **工程升级目标达成**：原审计指出的三大工程短板（Harness 控制平面与主业务平衡 Agent 割裂、`FileLockGuard` 缺死进程陈旧锁 TTL 恢复、`HITLGateController` 缺审批后崩溃 `UNKNOWN` 对账态）已全部在隔离分支 `feat/95plus-unified-balance-loop` 代码化落盘，并经 `11/11` 新增故障测试 + `398/398` 全仓回归 + CLI 端到端回滚演练实证通过。
- **零破坏红线守住**：所有受保护地图、共享战斗核、默认官方 Release、历史视觉基线均 100% 零改动，无任何密钥泄漏或残留进程。
