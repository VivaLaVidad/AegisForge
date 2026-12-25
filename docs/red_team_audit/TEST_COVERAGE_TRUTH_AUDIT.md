# 398 项测试独立红队审计报告（Test Coverage Truth Audit）

> **审计对象**：`D:\Workspace\AegisForge\artifacts\logs\20261225_011539_pytest_95plus_final.log` 与全仓 `tests/test_*.py`（58 个测试文件）

---

## 一、`20261225_011539_pytest_95plus_final.log` 原始日志逐项核验

| 核验项 | 独立实测结果 | 裁决 |
| :--- | :--- | :---: |
| 实际执行命令 | `python scripts/run_guarded_cmd.py --tag pytest_95plus_final -- python -m pytest tests/ -q --tb=short` | **VERIFIED** |
| pytest 退出码 | `0`（总耗时 `157.14s`） | **VERIFIED** |
| `collected` 数量（独立只读复核 `pytest --collect-only -q`） | **`398`**（跨 58 个 `test_*.py` 文件，无重复收集） | **VERIFIED** |
| `passed` / `failed` / `skipped` / `xfail` | **`398 passed` / `0 failed` / `0 skipped` / `0 xfail`** | **VERIFIED** |
| Warnings / 异常输出 | 日志末尾存在 1 条非致命 Python `atexit` 异常：`PermissionError: [WinError 5] 拒绝访问。: 'C:\Users\29771\AppData\Local\Temp\pytest-of-29771\pytest-current'`（Windows 临时目录符号链接清理权限问题，不影响用例断言，但应在报告中如实披露） | **VERIFIED_WITH_LIMITATIONS** |
| 是否存在 `-k` / `-m` 过滤或动态跳过？ | 命令未传过滤参数，日志点号数精确为 `72×5 + 38 = 398` 个 `.`，无 `s`（skip）或 `x`（xfail） | **VERIFIED** |
| 是否修改原有测试断言以制造通过？ | `git diff -- tests/` 为空，原有 387 项测试源码零修改；新增 `test_95plus_unified_balance_loop.py`（11 项） | **VERIFIED** |
| 测试副作用检查 | 运行全量 `pytest` 改写了仓库内 2 个已跟踪 JSON 文件的时间戳（`visual_regression_gate_last_run.json`、`content_agent_ledger.json`）——属于**测试污染已跟踪目录**的小工程瑕疵 | **VERIFIED_WITH_LIMITATIONS** |

---

## 二、全部 398 项测试按真实执行性质分类（58 个文件）

> **重要事实**：全部 398 项 `pytest` 均为**离线本地 CPython 3.12 确定性执行**，其中 **实时在线外部 LLM 调用测试 = `0` 项**，**实时启动 `UnrealEditor.exe` 进程的 GUI PIE 测试 = `0` 项**。

| 测试类别 | 代表测试文件（按实测收集数归类） | 用例数 | 真实覆盖边界与局限 |
| :--- | :--- | :---: | :--- |
| **1. Unit Tests（内核/数据结构/RAG/语音/规则）** | `test_liaozhai_combat_kernel_and_bugs.py` (8), `test_datatables_and_validator.py` (13), `test_hybrid_rag_and_ablation.py` (27), `test_roguelike_sim_core.py` (8), `test_tactical_game_loop.py` (4), `test_voice_and_scene_grounder.py` (11), `test_pact_forge_dsl_and_crn.py` (14), `test_phase_b_fun_metrics.py` (2), `test_phase_b_tier2_guardrails.py` (5), `test_m1_canonical_schemas_and_compatibility.py` (4), `test_m1_paired_crn_and_statistics.py` (4), `test_m1_single_source_of_truth.py` (3) | **103** | 真实执行确定性业务核心与数学校验，高可信度 |
| **2. Integration Tests（API / 编排 / 生命周期 / 看板 / 垂直切片评估）** | `test_api_e2e_and_edge_cases.py` (18), `test_memory_traits_a2a_director.py` (17), `test_phase3_playable_slice_eval_harness.py` (40), `test_phase4b_tutorial_rebalance_and_dynamic_hud.py` (13), `test_phase4c_vertical_slice_and_aigc_pack.py` (5), `test_phase5..15` 综合流程 (41), `test_phase_c..d8` 工程看板与资产校验 (37), `test_week4_playable_console_and_voice.py` (7), `test_balance_auditor_and_events.py` (3), `test_aigc_*` (5) | **186** | 多为 FastAPI `TestClient`、无头游戏桩或对已落盘产物 JSON/PNG 的一致性断言（注意：部分 Phase 测试检查的是历史落盘产物而非重新拉起 UE5） |
| **3. Fault Injection & Recovery Tests（故障注入/崩溃/恢复/并发）** | `test_95plus_unified_balance_loop.py` (11), `test_phase1_5_crash_and_recovery.py` (3), `test_phase1_5_transactions_and_concurrency.py` (4), `test_memory_redaction_and_chaos_fallback.py` (8), `test_config_gen_hitl_restart.py` (3), `test_rbac_and_concurrency_50c.py` (5), `test_phase1_copilot_*` (8) | **42** | 覆盖单机故障注入与模拟并发，但缺真实多进程锁竞争与真实掉电测试 |
| **4. LLM Mock / Offline Stub Tests** | `test_phase_a_llm_balance_agent.py` (5)（注：部分用例用假回调测试 Reflexion；`test_95plus_unified_balance_loop.py` 亦使用 `FakeDeterministicBalanceProvider`） | **5**（+11 跨类） | 验证解析/反思/兜底逻辑，**绝不等于真实大模型智能表现** |
| **5. Real Live Cloud LLM Tests** | *无*（真实云端测试位于独立脚本 `scripts/eval_pass_k_stability.py`，未纳入默认 `pytest`） | **0** | 合理（避免 CI 烧费与波动），但因此不可宣称 398 项测试覆盖实时云端 LLM |
| **6. UE5 Tests（适配器 / 桥接 / 磁盘资产校验）** | `test_m2_ue5_runtime_adapter.py` (6), `test_ue59_project_and_mcp_bridge.py` (9), `test_mcp_server_and_rollback.py` (5), `test_phase7_native_ue5_and_gameplay.py` (4) | **24** | 均在外部 CPython 下测试纯 stdlib 适配器、`MockUE5Adapter` 或扫描磁盘 `.uproject`/JSON 报告，**0 项在 pytest 期间启动真实 `UnrealEditor.exe`** |
| **7. Release & Baseline Protection Tests** | `test_m1_release_snapshot_and_rollback.py` (4), `test_phase14_baseline_protection.py` (2) | **6** | 真实测试不可变快照、SHA-256 篡改拦截、原子指针切换与回滚 |
| **8. Security & Red-Team Tests** | `test_phase_d7_pdf_strict_harness.py` (9), `test_phase1_5_security_hardening.py` (5), `test_phase1_5_canonical_and_redaction.py` (5), `test_mystery_arena_and_jailbreak.py` (15) | **32** | 覆盖已知红队规则、AST 沙盒、脱敏与越狱防御，高确定性回归保障 |
| **合计** | **58 个测试文件** | **398** | **100% 离线确定性通过，边界清晰** |

---

## 三、新增 11 项故障注入测试（`tests/test_95plus_unified_balance_loop.py`）专项深度审查

| 用例名 | 是否真触发目标故障？ | 红队发现的覆盖盲区 |
| :--- | :---: | :--- |
| `test_95p_01_happy_path_full_closed_loop_and_trace` | 正流程全链路验证 | 未断言 `trace["result"]["trace_path"]` 非空（因而漏掉了 `trace_path: null` 小缺陷） |
| `test_95p_02_llm_timeout_fail_closed` | **是**（注入 `TimeoutError`） | 未验证超时的失败结果被写入 `idempotency_ledger.json` 后会阻断同 `request_id` 的合理重试 |
| `test_95p_03_invalid_json_reflexion_heal_and_fail_closed` | **是**（非法 JSON 触发 2 次自愈与 3 次耗尽） | Fake 脚本按索引返回预设值，未验证模型真实消费了 Reflexion prompt |
| `test_95p_04_invalid_parameter_and_infinite_loop_rejected` | **是**（真实触发 `REJECTED_INFINITE_LOOP_RISK` 与 `REJECTED_OUT_OF_RANGE`） | 覆盖扎实 |
| `test_95p_05_duplicate_request_id_idempotent_replay` | **是**（串行两次提交，`call_count == 1`） | 仅测串行重复，未测双线程/双进程并发提交穿透（TOCTOU） |
| `test_95p_06_hitl_rejection_blocks_candidate_publish` | **是**（Gate 3 驳回阻断发布） | 未测省略 `approval_callback` 时的 `BLOCKED_HITL` 路径 |
| **`test_95p_07_crash_after_approval_unknown_reconciliation`** | **部分触发（存在重大漏测！）** | 仅在崩溃后直接测了 `reloaded_hitl.require_approved()`，**完全漏测了重启后以同一 `request_id` 再次调用 `loop.execute(req)`**，导致未能发现 `request_gate()` 覆写 `UNKNOWN` 态的 P0 漏洞（RT-01）！ |
| **`test_95p_08_budget_circuit_breaker_hard_stop`** | **触发熔断但时机错误** | 断言了 `FAILED_BUDGET`，但未断言 `expensive_provider.call_count == 0`，因此漏掉了“先调用模型再扣预算”的 P1 漏洞（RT-03）！ |
| `test_95p_09_stale_lock_recovery_vs_live_pid_exclusion` | **是**（死 PID+过期恢复 vs 当前活 PID 互斥） | 仅单进程模拟，未测多进程抢锁恢复、损坏锁文件、Windows 权限不足 PID 与 PID 重用 |
| `test_95p_10_post_publish_deterministic_rollback_and_ue5_loader_verify` | **是**（沙盒指针回滚 + CPython 适配器重载） | 仅验沙盒指针与 CPython 适配器，未验真实 UE5 进程，且未测 `inject_publish_hook` 抛错后的半态恢复 |
| `test_95p_11_official_release_and_locked_umaps_untouched` | **是**（真实比对前后 SHA-256） | 覆盖扎实 |
