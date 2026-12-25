# AegisForge 企业级可靠性整改与发布门禁解除方案（Remediation Plan · Phases 1–10）

> **设计原则**：最小修改优先 · 先写失败测试再修代码 · P0 先于 P1 · 零新外部重基础设施 · 真实 LLM 与真实 UE5 验证严格作为独立验收作业（绝不混入常规 `pytest` 回归套件） · 默认不合并 `main`、不推送 GitHub、不覆盖正式简历。

---

## 一、严格修改边界（白名单 vs 冻结红线）

### 1.1 允许修改/新增的文件白名单（Phases 1–10）
1. **核心可靠性代码（仅限 `apps/forge_harness/` 4 个文件 + 1 个轻量状态存储模块 + CLI）**：
   - `apps/forge_harness/state_store.py`（**拟新增**，约 250 行：基于 Python 标准库内置 `sqlite3` `WAL + BEGIN IMMEDIATE` 单库事务状态机与预算/幂等/发布台账，并提供同文件系统 `flush + os.fsync + os.replace` 原子 JSON 导出工具，零第三方新依赖）
   - `apps/forge_harness/hitl_gates.py`（Phase 1 & 3：显式合法状态转换表、阻断 `UNKNOWN / IN_PROGRESS` 被普通入口覆写、证据驱动对账、原子持久化）
   - `apps/forge_harness/model_router.py`（Phase 2：调用前预算预留 `reserve_budget`、实际用量结算 `settle_budget`、未知计费冻结 `BILLING_UNKNOWN`、`max_output_tokens` 硬约束）
   - `apps/forge_harness/isolation.py`（Phase 4 & 5：Windows `GetLastError() == 5` 区分、`ALIVE / DEAD / UNKNOWN` 三态进程探测、进程创建时间 + `lock_id` 所有权校验、`GuardedWritePolicy` 强制写入前哈希与路径边界校验）
   - `apps/forge_harness/unified_balance_loop.py`（Phases 1–7：接入严格状态机、`RT-08` 确定性发布幂等键与发布后崩溃自动识别、锁内幂等与瞬时/终态错误分级、调用前预算预留、6 层精确验证字段矩阵、`FAST_SANITY_EVAL` + 复用完整 8-Bot Paired CRN 退化门禁、Trace 顺序修复）
   - `apps/forge_harness/__init__.py`（导出更新）
   - `scripts/run_unified_balance_loop.py`（CLI 移除默认隐式自动批准，改为显式 `--approval-mode pending|approve|reject` 且默认 `pending`，并新增 `reconcile` 子命令/模式）
   - `scripts/verify_ue5_release_runtime.py`（Phase 6 **独立验收脚本**，仅在授权执行 UE 5.9 进程内 C/D/E 层验证时手动调用，绝不混入 `pytest`）
2. **测试套件（只增不减、绝不弱化既有 387 项断言）**：
   - `tests/test_95plus_unified_balance_loop.py`（补强 `provider.call_count == 0`、`trace_path` 非空与重入断言）
   - `tests/test_reliability_remediation_p0_p1.py`（**拟新增**：按 Phase 1–7 逐阶段先写失败红灯测试、再修至绿灯，覆盖崩溃恢复 13 场景、并发预算、多进程锁竞争、RBW 越权拦截与 CRN 退化拦截）
3. **测试副作用清理与文档（Phases 8–10）**：
   - Phase 8 核实后精确还原 4 个误脏时间戳文件（并修复对应测试使用 `tmp_path` 防止再次弄脏工作区）
   - `docs/reliability_remediation/*`（全部 14 份必修交付文档与原始测试日志归档）
   - Phase 9 同步 `README.md` 与 `docs/upgrade_95plus/JOB_REQUIREMENT_2026_MATRIX.md`（真实招聘链接与失效/时间标注）

### 1.2 绝对不触碰的冻结红线
- 零改动：`*.umap`、`*.uasset`、`apps/liaozhai_combat_kernel/resolver.py`、`sword_forge.py`、`data/releases/active_release.json`、所有历史官方 Release 快照、`visual-baseline-approved` / `d81a44a`、`docs/red_team_audit/*`、以及 `D:\Workspace\Resume_*` 下的正式简历文件。
- 零未经授权操作：不调用付费云端 LLM、不 `git merge main`、不 `git push`。

---

## 二、分阶段技术设计与验收标准（Phase 1 → Phase 10）

### Phase 1（P0 最高优先级）：`UNKNOWN` 严格状态机与发布后崩溃恢复（解决 `RT-01` + `RT-08`）

#### 1.1 明确请求与门禁状态机（兼容既有接口，禁止绕过）
定义显式有限状态集合与唯一合法转移图 `ALLOWED_TRANSITIONS`（非法转移一律抛 `IllegalStateTransitionError`；处于不可重入态时普通入口一律抛 `ReconciliationRequiredError`）：

```text
RECEIVED ──► PENDING_APPROVAL ──► APPROVED ──► IN_PROGRESS ──┬──► SUCCEEDED (终态)
   │                │                                        ├──► FAILED (区分 RETRYABLE_FAILURE / TERMINAL_FAILURE)
   │                └──► REJECTED_REWORK                     └──► UNKNOWN_PENDING_RECONCILIATION (阻断态)
   └──────────────────► FAILED                                         │
                                                        ┌──────────────┴──────────────┐
                                                        ▼ (仅限独立对账入口+充分证据)     ▼ (证据证明未发布/已回滚)
                                              RECONCILED_SUCCEEDED (终态)    RECONCILED_FAILED (可开新 request_id)
```
*(注：在 `HITLGateController` 层保留 `"EXECUTED"` 到 `"SUCCEEDED"` 的只读兼容映射，确保既有 `test_d7_04` 100% 原样通过。)*

#### 1.2 四道硬性防覆盖铁律
1. **所有普通入口前置状态守卫**：`request_gate()`、`approve()`、`require_approved()`、`loop.execute()` 在修改任何状态前必须先读取当前持久化状态：
   - 若当前状态为 `UNKNOWN_PENDING_RECONCILIATION` 或 `IN_PROGRESS`，**立即抛出 `ReconciliationRequiredError`**，绝不允许重置为 `PENDING_APPROVAL` 或 `APPROVED`。
   - 若当前状态为终态（`SUCCEEDED` / `RECONCILED_SUCCEEDED` / `TERMINAL_FAILURE`），拒绝状态重置（相同 `request_id` + 相同 `payload_sha256` 走幂等重放；不同 payload 抛 `IdempotencyPayloadConflictError`）。
2. **解决 `RT-08`（发布副作用已成功、本地 `mark_execution_completed` 未落盘即崩溃）**：
   - **独立确定性发布幂等键**：`release_idempotency_key = sha256(f"{request_id}::{base_release_id}::{canonical_patch_sha256}")`，候选版本号确定性绑定为 `rel_cand_{safe_req_id}_{release_idempotency_key[:10]}`（不再使用每次随机生成的 `run_id`！）。
   - 调用 `publish_release` **之前**，先将持久化状态原子推进并落盘为 `IN_PROGRESS`（同时写入预期的 `candidate_release_id`、`release_idempotency_key` 与 `expected_bundle_sha256`）。
   - 若进程在 `publish_release` 前、中、或发布成功后落盘 `SUCCEEDED` 前崩溃，重启后任何普通 `loop.execute(req)` 看到遗留的 `IN_PROGRESS` 状态时，**绝不再次调用 `publish_release`**，而是立即将其推进并持久化为 `UNKNOWN_PENDING_RECONCILIATION` 并抛出 `ReconciliationRequiredError`！
3. **证据驱动的独立对账入口 `loop.reconcile(request_id, operator, notes)`**：
   - 自动核查发布侧三项可验证物理证据：① 沙盒 `active_release.json` 当前指向；② `snapshots/<candidate_release_id>/manifest.json` 是否存在、`release_status == "PUBLISHED"` 且 `bundle_sha256 == expected_bundle_sha256`；③ `release_audit.jsonl` 是否存在对应 `PUBLISH` 成功记录。
   - **三分支裁决**：
     - 证据链完整证明已发布且哈希匹配 → 记录证据摘要、操作者、时间、依据，迁入 `RECONCILED_SUCCEEDED`；
     - 证据链完整证明未发布（指针仍在 `base_release_id` 且目标快照未处于活跃态）→ 记录证据，迁入 `RECONCILED_FAILED`；
     - 文件损坏、指针指向第三方未知版本、或哈希不一致（证据不足/冲突）→ **拒绝强行收敛，继续保持 `UNKNOWN_PENDING_RECONCILIATION`** 并记录失败对账审计日志！

#### 1.3 Phase 1 必过测试矩阵（先写失败测试，共 13+ 场景）
完整覆盖任务书 3.4 节全部 13 项场景（审批后崩溃、发布前崩溃、发布中崩溃、**发布成功后落盘前崩溃**、`UNKNOWN` 重启、同 `request_id` 重调 `loop.execute()`、`UNKNOWN` 重调 `request_gate()`、`UNKNOWN` 重调 `approve()`、对账成功、对账失败、**对账证据不足保持 `UNKNOWN`**、对账中再崩溃、**双进程 `multiprocessing` 同时执行同一 `request_id`**），逐项断言持久化状态、0 重复发布、`provider.call_count`、Trace 与异常类型。

---

### Phase 2（P1）：调用前原子预算预留、结算与并发安全（解决 `RT-03`）

1. **严格 11 步执行顺序**：
   - 请求解析 → 输入 Token 预估（保守字符/字节上界估算）→ 强制绑定 `max_output_tokens`（写入 Provider 请求体 `max_tokens`）→ 查询持久化账户/任务累计已用与冻结额度 → **跨进程原子预留 `reserve_budget(task_id, call_id, max_estimated_usd)`** → 预留成功才调用 `provider.generate()`（预留失败直接抛 `BudgetExceededError`，确保 **`provider.call_count == 0`**）→ 获取实际 `prompt_tokens / completion_tokens` → `settle_budget()` 按实耗结算并释放多余预留（若实耗超出预估仍如实计入累计花费并触发后续熔断；若单次调用超硬上限则记录超支告警并阻断后续步骤）→ 若调用超时/连接中断无法确认服务端是否已计费，将预留单标记为 **`BILLING_UNKNOWN_HELD`（不错误释放预留额度，防止重试刷爆预算）**。
2. **跨进程并发原子性**：
   - 预算预留与结算存储在 `state_store.py` 的 SQLite `WAL + BEGIN IMMEDIATE` 排他写事务中（而非仅靠进程内 Python `dict` 或 `threading.Lock`），天然防御多线程与多进程同时读取剩余额度导致的双花超额预留。
3. **Phase 2 测试要求**：覆盖预算不足时 `provider.call_count == 0`、多线程与多进程并发抢同一预算池零超额、调用失败释放 vs 超时计费未知冻结、同 `request_id` 重试不重复预留、真实用量缺失保守按预留额结算、`max_output_tokens` 传入请求体校验（全程离线，不调付费模型）。

---

### Phase 3（P1）：持久化存储架构升级、幂等临界区与 Trace 完整性（解决 `RT-04`）

1. **持久化存储方案评估与选型（遵循 5.1 节要求，不夸大 `os.replace()`）**：
   - **客观边界**：单文件临时文件写入 + `f.flush()` + `os.fsync(fd)` + `os.replace(tmp, target)` 仅能保证**单个文件**在单机本地文件系统上的原子替换（崩溃时旧文件可读、不出现半截 JSON），**绝不是跨多个 JSON 文件（如同时写 `idempotency_ledger.json` + `hitl_checkpoint.json` + `budget.json`）的 ACID 事务**。
   - **零新基础设施最优解**：Python 3.12 标准库内置 `sqlite3`（仓库已广泛使用 SQLite），我们在 `<work_dir>/unified_loop_state.sqlite3` 中使用单库 `BEGIN IMMEDIATE` 事务统一承载 `requests`（幂等与状态机）、`hitl_gates`、`budget_ledger`、`release_ops` 四张表实现真正的跨表原子提交；同时所有对外可读的 JSON 快照（`hitl_checkpoint.json`、Trace JSON、Summary JSON）全部改用标准同目录临时文件 + `flush` + `os.fsync` + `os.replace` 原子导出，并增加 JSON 损坏检测与从 SQLite 真相源恢复/显式报错机制。
2. **幂等临界区与错误分级**：
   - 将幂等读取与 `RECEIVED / IN_PROGRESS` 占位登记严格置于**同一事务/文件锁临界区内**，彻底消灭 `execute()` 锁前检查的 TOCTOU 窗口。
   - 校验 `payload_sha256`：同一 `request_id` 若携带不同 `designer_intent / telemetry_summary`，立即拒绝并抛 `IdempotencyPayloadConflictError`。
   - 明确区分 5 类结果状态：`SUCCEEDED`（幂等重放）、`IN_PROGRESS`（拒绝并发重入）、`UNKNOWN_PENDING_RECONCILIATION`（阻断待对账）、`TERMINAL_FAILURE`（如越权/非法规则耗尽，永久拒绝同 ID 重跑）、`RETRYABLE_FAILURE`（如上游瞬时连接失败且未进入发布阶段，允许显式携带 `allow_retry_transient=True` 安全重试并复用原任务预算账本）。
3. **Trace 完整性修复**：
   - 先确定 `tpath` 并赋给 `result.trace_path`，再执行原子落盘，确保 JSON 内 `trace_path` 100% 真实有效；关联 `request_id`、`execution_id (run_id)`、`release_idempotency_key`，并在失败、阻断、对账、回滚每一步落盘可追溯记录。

---

### Phase 4（P1）：Windows 与跨平台文件锁安全（解决 `RT-05`）

1. **三态进程探测 `probe_process_status(pid, expected_create_time) -> ProcessStatus` (`ALIVE | DEAD | UNKNOWN`)**：
   - 在 Windows 上使用 `ctypes.WinDLL("kernel32", use_last_error=True)`：
     - 调用 `OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)`：
     - 若返回句柄为 `0`，立即读取 `ctypes.get_last_error()`：
       - `ERROR_INVALID_PARAMETER (87)` → 进程不存在，返回 **`DEAD`**；
       - `ERROR_ACCESS_DENIED (5)` → 进程存在但当前用户无权限打开句柄，保守返回 **`ALIVE`**（绝不误判为 `DEAD`！）；
       - 其他未知错误码 → 返回 **`UNKNOWN`**（保守不删锁！）。
     - 若成功打开句柄，不仅检查 `GetExitCodeProcess == STILL_ACTIVE (259)`，同时调用 `GetProcessTimes` 读取进程 `CreationTime`（100ns FILETIME 整数）：若锁文件记录了 `process_create_time` 且与当前该 PID 的 `CreationTime` 不一致，说明**原进程已死且 OS 发生了 PID 重用** → 安全判定原持有者 **`DEAD`**！
   - **恢复铁律**：仅当原持有者明确判定为 `DEAD` **且** 锁年龄 `>= stale_ttl_seconds` 时才允许恢复陈旧锁；`ALIVE` 或 `UNKNOWN` 一律抛 `LockAcquisitionError`。
2. **严格锁所有权与安全 `release()`**：
   - 锁文件写入完整元数据：`lock_id (uuid4)`、`pid`、`process_create_time`、`request_id`、`owner`、`acquired_at_utc` + `payload_sha256` 完整性校验码，并在 `os.write` 后执行 `os.fsync(fd)`。
   - `release()` 必须先重读锁文件，**仅当文件完好且 `lock_id == self.lock_id` 且 `pid == os.getpid()` 时才执行 `unlink()`**；非持有者或锁已被替换时拒绝删除并记录告警。
3. **Phase 4 Windows 真机测试矩阵**：完整覆盖活进程锁、已退出真实子进程锁、`ERROR_ACCESS_DENIED (5)` 模拟/系统高权限 PID（如 PID 4 `System` 实测只读探测）、不存在 PID、PID 重用（`CreationTime` 不匹配）、锁文件损坏、锁文件被替换、`multiprocessing` 多进程真实抢锁竞争、持有者异常退出、非持有者调用 `release()`。

---

### Phase 5（`RT-06`）：隔离边界厘清与 Read-before-Write 强制约束

1. **明确隔离架构取舍（不强塞冗余 Worktree，诚实准确描述）**：
   - 评估结论：`UnifiedBalanceClosedLoop` 操作的对象是运行时候选 Release JSON 数据包（而非仓库 Python/C++ 源码），现有 `sandbox_releases/` 目录隔离 + 不可变快照机制已完全隔离正式 `data/releases/`，无需在每次平衡运行中强行创建数百 MB 的 `git worktree`（那会拖慢 10 倍且与二进制资产无关）。
   - **整改动作**：在代码注释、架构文档和简历建议中**明确区分**“Git Worktree 代码事务隔离（`WorktreeTransaction`）”与“沙盒 Release 目录隔离”，绝不宣称 Worktree 已参与 `UnifiedBalanceClosedLoop`。
2. **让 `ReadBeforeWriteSnapshot` 成为真正的强制写入门禁（零绕过路径）**：
   - 定义受保护只读路径集（正式 `data/releases/`、`data/canonical/`、`apps/liaozhai_combat_kernel/`、`ue5_rift_echoes/Content/**/*.umap|*.uasset`、`artifacts/phase14/visual_baseline/`）与授权可写根目录（`self.work_dir`）。
   - 在 `isolation.py` 中升级 `ReadBeforeWriteSnapshot` / `GuardedWriteGate`：
     - 统一闭环内所有文件写入（沙盒源文件暂存、状态快照导出、Trace 导出、Summary 导出）及读取后校验均必须通过 `GuardedWriteGate`：
     - ① 写入前校验目标路径必须位于授权 `work_dir` 内且不在任何冻结保护路径内（越权立即拒绝并写入安全拒绝 Trace）；
     - ② 在发布候选包前，强制对 Step 4 采集的 3 个沙盒基线文件执行 `assert_no_unexpected_drift()` 校验基线 SHA-256 未在运行中途被篡改（若基线哈希漂移立即中止发布并记录漂移详情）；
     - ③ 对更新型文件（如快照导出）强制先采样原文件 SHA-256、记录写前/写后状态哈希至 Trace。

---

### Phase 6（`RT-02`）：UE5 六层验证字段重构与独立真机验证作业

1. **彻底废弃误导性的 `ue5_loader_verified` 布尔字段**，在 `BalanceLoopResult` 与 Trace Schema 中替换为精确的 6 层验证结构 `runtime_verification`：
   - `level_a_python_read`: `"PASS" | "FAIL" | "NOT_RUN"`（外部 Python 读取 Release）
   - `level_b_python_sha256`: `"PASS" | "FAIL" | "NOT_RUN"`（外部 Python SHA-256 & Schema 校验）
   - `level_c_ue5_python_plugin`: `"PASS" | "FAIL" | "NOT_RUN"`（`UnrealEditor` 进程内 `PythonScriptPlugin` 执行）
   - `level_d_ue5_runtime_content`: `"PASS" | "FAIL" | "NOT_RUN"`（UE5 `RiftTableRuntime` 加载并使用候选 Release 内容）
   - `level_e_gui_pie`: `"PASS" | "FAIL" | "NOT_RUN"`（GUI PIE 启动并发生至少一次使用新数值的真实卡牌结算）
   - `level_f_packaged_build`: `"PASS" | "FAIL" | "NOT_RUN" | "BLOCKED"`（独立打包 `.exe`，零 C++ 架构下如实记为 `"BLOCKED"`）
   - 同时保留顶层布尔字段：`release_adapter_verified: bool`、`executed_inside_ue5: bool`（常规离线 CLI 运行时严格为 `False`，绝不混淆！）。
2. **独立 UE 5.9 进程验证作业（与 `pytest` 严格物理分离）**：
   - 编写独立验收脚本 `scripts/verify_ue5_release_runtime.py`（通过 `UnrealEditor-Cmd.exe` / `UnrealEditor.exe -ExecutePythonScript=...` 在真实 UE 5.9 进程内加载候选沙盒 Release，执行一次使用新 `CARD_ClockShield` 数值的真实战斗行为，并在 UE 日志中输出 `Release ID`、`Manifest SHA-256`、`Python sys.version (3.13)` 与时间戳，且全程保证 `.umap` 零保存零漂移）。
   - 执行前检查 GPU 独占（绝不与 `pytest` 并行）；若某一层（如 GUI PIE 或 F 层 Packaged Build）受限未跑或阻断，如实标记 `NOT_RUN` 或 `BLOCKED`。

---

### Phase 7（`RT-07`）：评测可信度升级（`FAST_SANITY_EVAL` + 完整 8-Bot Paired CRN 退化门禁）

1. **准确重命名并升级快速冒烟评测**：
   - 将当前 2 波轻量评测明确标记为 `eval_tier = "FAST_SANITY_EVAL"`，修正初始手牌/牌组抽样为真实起始牌库构筑（消除前后胜率全 `0.0` 的失真问题），输出样本量与不确定性说明。
2. **直接复用现有完整 8 策略 Paired CRN 体系（零重复造规则）**：
   - 在 `UnifiedBalanceClosedLoop` 中接入仓库现有的 `apps/forge_backend/game_data/balance/phase14_eight_bot_benchmark.py` / `six_policy_crn.py`（真实 `RiftTableRuntime` 10 层全流程、敌人意图、商店/奇遇/经济、8 策略 Bot、`wilson_ci_95` 与 `paired_delta_ci_95`），提供 `FULL_PAIRED_CRN_EVAL` 模式。
   - 输出多维指标：各策略胜率及 95% Wilson CI、平均通关层数、平均回合数、平均剩余 HP、卡牌选择/打出分布、流派表现、失败层分布及样本量标注。
3. **硬性数值退化阻断门禁（Regression Gate）**：
   - 候选 Patch 若触发以下任一退化（如技能单调梯度破坏 `basic_bot > expert_bot`、`expert_bot` 胜率暴跌超阈值或飙至无脑 100% 满血通关、新增死卡/无脑必抓 OP 卡），直接置 `status = "REJECTED_CRN_REGRESSION"`，**严禁进入 Release 晋升**！

---

### Phase 8：独立验收、测试副作用溯源清理与全仓回归

1. **处理 4 个测试副产物文件**：
   - 核对 `git diff` 确认 `visual_regression_gate_last_run.json`、`content_agent_ledger.json`、`repo_release_audit.json`、`repo_release_audit.md` 100% 为上一轮测试/脚本自动写入的时间戳变更且无任何用户手工修改；保存 diff 证据后精确恢复基线，并检查对应测试确保优先使用临时路径避免无故弄脏工作区。
2. **9 大类分层测试执行与原始日志归档**：
   - 离线回归套件（Unit / Integration / Concurrency / Fault Injection / Security）：统一通过 `scripts/run_guarded_cmd.py` 执行并保存完整原始日志、起止时间与环境信息。
   - 外部独立作业：**Real LLM**（未经用户明确预算授权绝不调用，如实记为 `NOT_RUN`）、**UE5 Process / PIE**（单独独占 GPU 执行并归档 UE 原生日志）、**Packaged Build**（如实记为 `BLOCKED`）。

---

### Phase 9：项目文档、一手招聘矩阵与简历同步建议

1. **更新 10 项工程文档**：同步 `README.md` 与 `docs/reliability_remediation/` 下的状态机、崩溃恢复、预算治理、持久化与幂等、Windows 锁安全、RBW 强制约束、UE5 六层验证、CRN 评测、测试覆盖与 Demo Runbook，每一项明确标注：`已实现 / 已测试 / 已在真实环境运行 / 已发布 / 尚未验证 / 当前阻断`。
2. **重构 `JOB_REQUIREMENT_2026_MATRIX.md`**：通过实时检索采集具备**真实官方或招聘平台原始链接、可确认时间、明确校招/社招分类、原文要求摘录、样本数 `N`、采集时间及失效标记**的一手岗位样本，彻底剔除无链接二手文章汇总。
3. **输出 `RESUME_EVIDENCE_UPDATE.md`（绝不自动覆盖用户正式简历）**：严格区分“当前已公开 `origin/main` 可写内容”与“本分支待合并推送后才可解锁的内容”，彻底消除“398 未推先写”“离线适配器冒充 UE5 Runtime”“沙盒指针回滚写成全系统一键回滚”等风险。

---

### Phase 10：发布准备度独立终审（`RELEASE_READINESS_FINAL.md`）

- 逐条回答任务书第 12 节全部 **16 个终审问题**，严格使用 `VERIFIED / VERIFIED_WITH_LIMITATIONS / NOT_VERIFIED / FAILED / BLOCKED`。
- 按第 14 节 7 维权重（状态机与崩溃恢复 20%、幂等持久化并发 20%、预算治理 10%、隔离与写入保护 10%、UE5 真实性 15%、评测与测试可信度 15%、文档与证据一致性 10%；任一 P0 未过封顶 69 分且强制 `BLOCKED`）诚实打分。
- **即使全部通过也绝不自动执行 `git merge` 或 `git push`，停下等待用户最终审查与授权。**

---

## 三、请求用户审查与 Phase 1 授权点

请您审查本 `REMEDIATION_PLAN.md` 与 `PHASE_0_BASELINE.md`：
1. 上述**修改文件白名单**与**冻结保护名单**是否符合您的预期？
2. **Phase 1 状态机设计**（`UNKNOWN_PENDING_RECONCILIATION` / `IN_PROGRESS` 硬阻断 + 确定性 `release_idempotency_key` 解决发布成功后崩溃窗口 + 物理证据驱动的三分支 `reconcile`）及 **Phase 3 采用 Python 内置 `sqlite3` (`BEGIN IMMEDIATE`) 承载跨表原子状态 + `os.fsync/os.replace` 导出 JSON** 的设计是否批准进入实施？

获得您的确认后，我将严格按 **“先写失败测试 → 最小修复 → 针对性测试 → 副作用核查 → 交付证据”** 进入 Phase 1。
