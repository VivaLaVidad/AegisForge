# PHASE1_EVIDENCE_MATRIX — 交付声明与源码/实测五列证据矩阵

> 逐项核对 10 份既有 `PHASE1_*.md` 交付文档与 `phase1_real_evidence.json`，绝不轻信任何未复核声明。

| 声明（来自 Phase 1 报告） | 实际实现（精确文件与符号） | 测试覆盖 | 独立审计证据 | 审计结论 |
|---|---|---|---|---|
| 分支 `feat/phase1-copilot-orchestrator`，HEAD `fece102`，4 个阶段性提交 | Git 历史实查：`05f8281` → `cf588b6` → `819cc01` → `fece102`，父提交 `bd7ffb2` | — | `git log --graph` & `git status --porcelain=v1`（空） | **已证实（PASS）** |
| 游戏本体与旧铜炉图零改动（`GAME_AND_LEGACY_GRAPH_DIFF_LINES=0`） | `apps/liaozhai_combat_kernel/`, `ue5_rift_echoes/`, `config_gen_graph.py` 均不在 16 个变更文件中 | 全量 180 旧测试未改断言 | `git diff feat/phase0-foundation..HEAD` 输出 0 行 | **已证实（PASS）** |
| 10 份 `PHASE1_*.md` 与 `phase1_real_evidence.json` 完整存在 | 位于外部 Artifact 目录，**不在项目 Git 仓库内** | — | `Get-ChildItem` 核实 10 份 `.md` + `scratch/phase1_real_evidence.json` 均存在 | **部分证实（文档未入库）** |
| 业务 DB 记录 `runs=1, steps=6, tool_calls=5, approvals=1`；Checkpoint `checkpoints=9, writes=25` | 仅产生于一次性临时目录 `tempfile.mkdtemp(prefix="p1_evi_")` | `test_scenario_abc_*` 复现同类计数 | 磁盘 `data/aegisforge_dev.db` 为旧库（12/13），**无 `data/copilot_checkpoints.db`**；存活 `:8080` 进程 `COPILOT_ROUTES=0` | **部分证实（仅临时隔离库，非主服务/主 DB）** |
| 7 态任务状态机严格拒绝非法转换 | `state_machine.py::validate_task_transition`；但 `orchestrator.py::_transition_task` **缺 SQL CAS** 且 `approvals.py::reject` 另起锁直接改表 | `test_task_state_machine_rejects_all_illegal_transitions` | 代码审计证实单进程 `reject` 竞态与多 Worker 不安全（`P0-4`） | **部分证实（存在 P0-4 并发缺陷）** |
| L0–L4 权限网关覆盖全部层级，拒权留痕 | `policy.py::PolicyEngine.authorize` + `tools.py::_record_denied` | `test_l0_to_l4_policy_boundaries_and_denied_audit_trails` | ADV-10 直调拦截 **PASS**；但 **P0-1** `git_branch_override` 可 100% 绕过 L3 守卫！且 **P1-1** 同租户 QA 可取消他人任务 | **存在严重绕过（FAIL — P0-1, P1-1）** |
| L4 审批防篡改、防重放、并发安全、与执行解耦 | `approvals.py::CopilotApprovalService`（CAS `verify_and_consume_for_l4`） | `test_approval_*` | ADV-1 10 协程并发消费 **PASS (1/10)**、ADV-4 篡改拦截 **PASS**；但存在 **P0-3** 消费与 `STARTED` 分两事务、**P1-2** 规范化哈希口径不一致、**P1-4** `pending_approval_id` 漏滤、**P1-6** 分页漏数据 | **部分证实（P0-3, P1-2, P1-4, P1-6）** |
| 重复请求不产生重复副作用（幂等保障） | `orchestrator.py:498`, `tools.py:343` | `test_lifecycle_*`, `test_scenario_abc_*` | **ADV-2 FAIL**（5 协程并发爆 4× `IntegrityError`）、**ADV-3/3b FAIL**（同幂等键不同 payload 静默返回旧结果） | **存在高危缺陷（FAIL — P0-2）** |
| `UNKNOWN_OUTCOME` 独立保存且禁止自动重试 | `tools.py:468-484` + `UnknownToolOutcomeError` | `test_scenario_d_unknown_outcome_blocks_automatic_retry` | 正常异常路径有效；但缺崩溃遗留 `STARTED` 转 `UNKNOWN_OUTCOME` 机制与人工对账接口 | **部分证实（缺崩溃恢复与对账）** |
| Trace JSON 完整导出且敏感信息递归脱敏 | `trace.py::redact_sensitive`, `export_task_trace` | `test_scenario_abc_*`（仅测 `api_key`/`password`） | **ADV-11 FAIL**：`X-API-KEY`/`JWT`/`auth`/`pwd` 全部泄漏，`X-Request-ID` 161 字符无校验 | **部分证实（存在 P1-3, P1-5 绕过）** |
| 跨进程重启后可恢复待审任务且前置步骤不重跑 | `orchestrator.py::resume_task` + `AsyncSqliteSaver` + 拆分 `prepare_approval`/`wait_approval` 节点 | `test_scenario_abc_*`（同一 pytest 进程内销毁重建 `app1`→`app2`） | `steps=6` 无重跑证实；但属同进程重建实例模拟重启，真实操作系统跨进程 `kill -9` 窗口为 `NOT_RUN` | **已证实（限单进程模拟重启）** |
| 未接真实 LLM、未伪造 Token、所有 Mock 标 `execution_mode="mock"` | `provider.py::DeterministicStubProvider`, `token_usage=None` | 断言 `token_usage is None` | 真实；但 `readonly_status_check` 也被硬编码为 `mock`（`P2-1`），全部写工具为 **`MOCK_ONLY`** | **已证实（`MOCK_ONLY`）** |
| UE 5.9 实机 PIE 兼容 | 未执行 | 无 | 端口 30010 未监听 | **`NOT_RUN`** |
