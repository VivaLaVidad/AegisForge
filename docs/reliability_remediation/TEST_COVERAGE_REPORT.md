# 全仓测试覆盖与九类分层统计报告（TEST_COVERAGE_REPORT）

- **执行环境**：Windows 11 / Python 3.12.7 / pytest 8.4.2
- **工作目录**：`D:\Workspace\AegisForge`
- **全仓原始日志**：`artifacts/logs/phase8_full_repo_pytest.log`
- **全仓执行命令**：`python -m pytest tests/ -v --tb=short`
- **全仓实测结果**：**`455 passed, 0 failed, 0 skipped, 0 errors in 164.51s (0:02:44)`**（退出码 `0`）

*(注：Windows 下 pytest 退出阶段存在 1 条非致命 `atexit` 临时目录符号链接权限警告 `PermissionError: [WinError 5]` on `%TEMP%\pytest-current`，不影响退出码 `0` 与全部 455 项断言。)*

---

## 一、分阶段专项 vs 全仓独立统计（严禁混算）

| 测试集合 | 实际测试文件 | 实测结果 (`passed / failed / skipped / errors`) | 原始日志路径 |
| :--- | :--- | :---: | :--- |
| **Phase 1 专项** | `tests/test_reliability_remediation_p0_p1.py` | **`23 / 0 / 0 / 0`**（另全仓内复跑 `23 / 0 / 0 / 0`） | `artifacts/logs/phase1_green_targeted_tests.log` |
| **Phase 2 专项** | `tests/test_phase2_budget_governance.py` | **`14 / 0 / 0 / 0`**（另全仓内复跑 `14 / 0 / 0 / 0`） | `artifacts/logs/phase2_green_targeted_tests.log` |
| **Batch 1 专项** | `tests/test_phase3_to_5_reliability_hardening.py` | **`13 / 0 / 0 / 0`**（联合 Phase 1/2 70 项全绿） | `artifacts/logs/phase3_5_green_targeted.log` |
| **Batch 2 专项** | `tests/test_phase6_to_7_ue5_truth_and_crn.py` | **`7 / 0 / 0 / 0`**（另 160 局 8 策略 `full_crn` + 48 局负向控制） | `artifacts/logs/phase6_7_green_targeted.log` |
| **全仓回归（全部 `tests/`）** | 全部测试文件（455 项） | **`455 / 0 / 0 / 0`** | `artifacts/logs/phase8_full_repo_pytest.log` |

---

## 二、九类测试覆盖矩阵

| # | 测试类别 | 代表测试文件 | 本轮运行 | 通过 | 失败 | 跳过 | 证据等级 | 未覆盖内容 |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **1** | **Unit Tests** | `test_liaozhai_combat_kernel.py`, `test_phase_d5_sword_and_toolchain.py`, `test_phase1_copilot_lifecycle.py` 等 | 330+ | 330+ | 0 | 0 | `VERIFIED` | 非 Windows POSIX `GetProcessTimes` 替代逻辑 |
| **2** | **Integration Tests** | `test_95plus_unified_balance_loop.py`, `test_m2_ue5_runtime_adapter.py`, `test_api_e2e_and_edge_cases.py`, `test_phase6_to_7_ue5_truth_and_crn.py` | 45+ | 45+ | 0 | 0 | `VERIFIED` | 真实网络外部云端服务集成 |
| **3** | **Concurrency Tests** | `test_reliability_remediation_p0_p1.py` (`P1-04/16/17`), `test_phase2_budget_governance.py` (`P2-04/05`), `test_phase3_to_5_reliability_hardening.py` (`P3-01`, `P4-04`) | 9 | 9 | 0 | 0 | `VERIFIED` | 跨机分布式锁/远程数据库并发 |
| **4** | **Fault Injection Tests** | `test_reliability_remediation_p0_p1.py` (`P1-09..11/18/19/23`), `test_phase2_budget_governance.py` (`P2-10/11/13/14`), `test_phase3_to_5_reliability_hardening.py` (`P3-02/04`, `P4-03`, `P5-04`) | 18 | 18 | 0 | 0 | `VERIFIED` | 真实宿主机断电/内核崩溃 |
| **5** | **Security / Isolation Tests** | `test_phase_d7_pdf_strict_harness.py` (`SEC-01..10`), `test_phase3_to_5_reliability_hardening.py` (`P5-01..03`), `test_phase1_5_security_hardening.py` | 15+ | 15+ | 0 | 0 | `VERIFIED_WITH_LIMITATIONS` | OS 级进程沙盒隔离（当前为应用级 WriteGuard） |
| **6** | **LLM Mock Tests** | `test_95plus_unified_balance_loop.py`, `test_phase2_budget_governance.py`, `test_phase3_to_5_reliability_hardening.py` | 35+ | 35+ | 0 | 0 | `VERIFIED` | 真实云端供应商响应波动与真实计费账单 |
| **7** | **Real LLM Tests** | `scripts/eval_pass_k_stability.py`（本轮按红线禁止调用付费 API） | **0** | **0** | **0** | **0** | **`NOT_RUN`** | 本轮零付费云端调用（仅保留历史 `qwen3.7-plus` 24 次档案） |
| **8** | **UE5 Process Tests** | `scripts/verify_ue5_release_runtime.py`（真实 `UnrealEditor-Cmd.exe` UE 5.9.0 PID `6432`） | **1** | **1** | **0** | **0** | **`VERIFIED_WITH_LIMITATIONS`** | Layer C 实测 PASS；Layer D（关卡运行时生效）与 Layer E（本轮 GUI PIE）为 `NOT_RUN` |
| **9** | **Packaged Build Tests** | `scripts/package_win64_demo.ps1` | **0** | **0** | **0** | **0** | **`NOT_RUN`** | 未执行 `RunUAT BuildCookRun` 与独立 EXE 实机启动 |
