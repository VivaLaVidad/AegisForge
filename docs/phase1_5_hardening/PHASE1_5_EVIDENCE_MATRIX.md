# PHASE1_5_EVIDENCE_MATRIX — Phase 1.5 缺陷 → 实现 → 测试 → 实证五列总表

> **全量测试证据**：`python -m pytest tests/ -v` → 退出码 `0`，**`205 passed in 91.37s`**（分支 `feat/phase1.5-hardening`）。

| 问题编号 | 实施 Commit | 关键代码位置 | 自动化测试函数 | 最终裁决状态 |
|---|---|---|---|---|
| **P0-1**（生产后门移除） | `6c4e5b9` | `copilot_routes.py:32-35`, `tools.py:77-82`, `policy.py:130-141`, `orchestrator.py:60-115` | `test_p0_1_production_api_rejects_all_test_backdoors` + 3 既有测试迁移 | **`PASS`** |
| **P0-2**（可信幂等与并发唯一键） | `a854380` | `entities.py:231`, `state_machine.py:224-289`, `orchestrator.py`, `approvals.py`, `tools.py:_resolve_existing_tool_call` | `test_c1_c2_adv1_adv2_*`, `test_c3_adv3_adv3b_adv8_*` | **`PASS`** |
| **P0-3**（`TX-Reserve` + `TX-Complete` + 对账） | `1560841`, `bfd1b38` | `approvals.py:verify_and_consume_in_session`, `policy.py:authorize_in_session`, `tools.py:invoke`, `mark_stale_started_as_unknown`, `reconcile_unknown_outcome` | `test_p0_3_tx_reserve_rollback_never_burns_l4_approval`, `test_fault_b_c_adv12_*` | **`PASS`**（限 `MOCK_ONLY` 工具） |
| **P0-4**（任务状态 SQL CAS + 单事务所有权） | `a40b071`, `bfd1b38` | `orchestrator.py:transition_task_in_session`, `cancel_task`, `reject_approval`; `approvals.py:reject_in_session` | `test_c4_c5_c6_c7_task_cas_and_approval_races_with_db_invariants` | **`PASS`**（单进程 SQLite；多 Worker **`NOT_RUN`**） |
| **P1-1**（任务/Trace/审批所有权隔离） | `9f91b03` | `policy.py:assert_can_{read,cancel,resume}_task`, `assert_can_read_approval`; `orchestrator.py`, `trace.py`, `approvals.py` | `test_p1_1_ownership_and_cross_user_isolation_adv9_adv4_adv10` | **`PASS`** |
| **P1-2**（统一规范化哈希） | `88e320a` | `apps/forge_backend/copilot/canonical.py`; `tools.py:normalize_arguments` | `test_p1_2_canonical_hash_fixed_vectors_*`, `test_p1_2_tool_argument_normalization_*` | **`PASS`** |
| **P1-3**（`X-Request-ID` 校验与透传） | `8685009` | `trace.py:validate_or_generate_request_id`; `main.py:attach_request_id` | `test_p1_3_request_id_validation_adv11`, `test_p1_3_p1_4_p1_5_*` | **`PASS`** |
| **P1-4** (审计 P1-5，递归脱敏强化) | `f215c8c` | `trace.py:is_sensitive_key`, `redact_string`, `redact_sensitive`; `copilot_routes.py:124,146,157` | `test_p1_4_hardened_recursive_redaction_adv11_and_no_false_positives` | **`PASS`** |
| **P1-5** (审计 P1-4，终态 `pending_approval_id` + 消 N+1) | `e63f75f` | `orchestrator.py:get_pending_approval_id`, `get_pending_approval_ids_map`; `copilot_routes.py:210` | `test_p1_3_p1_4_p1_5_*` | **`PASS`** |
| **P1-6**（SQL 过期同步与分页） | `87a9d13` | `approvals.py:list_approvals` | `test_p1_6_sql_approval_pagination_and_expiry_filter` | **`PASS`** |
| **P2-1**（多中断点 / `execution_mode` / 过期 409） | `56a3f5a` | `orchestrator.py:register_workflow`, `resume_task` | `test_p2_1_approved_expiry_409_and_multi_interrupt_workflow`, `test_lifecycle_*` | **`PASS`** |
| **P2-2**（显式 `tenant_id` 查询过滤） | `a854380`, `9f91b03` | `tools.py`, `trace.py` + 修正 2 处既有测试 | 全量 205 测试 | **`PASS`** |
| **P2-3**（Windows `\` / UNC 路径穿越） | `56a3f5a` | `tools.py:_apply_isolated_mock_patch` | `test_p2_3_windows_backslash_and_unc_path_traversal_rejected` | **`PASS`** |
| **P2-4**（文档入库 & Live `:8080` 重启） | 本文档提交 | 全部 Phase 1.5 文档入库 `docs/phase1_5_hardening/`；`PID 14984` 按指令未动 | 独立双子进程重启 `PASS`；Live `:8080` 延后 | 文档 **`PASS`** / Live `:8080` **`NOT_VERIFIED`** |
| **受保护游戏路径零修改** | 全程 | `apps/liaozhai_combat_kernel/`, `ue5_rift_echoes/`, `config_gen_graph.py` | `git diff feat/phase0-foundation..HEAD` = `0 行` | **`PASS`** |
| **UE 5.9 PIE 实机验证** | — | 未触碰 UE5 工程 | 未执行 | **`NOT_RUN`** |
| **真实 LLM 推理与外部写工具** | — | 本阶段禁止接入 | 未接入 | **`MOCK_ONLY`** / **`DESIGNED_NOT_IMPLEMENTED`** |
