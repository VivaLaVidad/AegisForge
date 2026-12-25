# Phase 0 — 基线复核、受保护资产哈希与 16 步调用链全量追踪

> **阶段性质**：只读基线复核（零业务代码、零测试代码、零资产、零 Git 状态修改）  
> **采集时间**：2026-12-25 09:51–09:55 (UTC+8)  
> **仓库路径**：`D:\Workspace\AegisForge`

---

## 一、Git、进程、锁文件与保护基线实测记录

### 1.1 Git 分支与远端指向
- **当前本地分支**：`feat/95plus-unified-balance-loop`
- **当前本地 `HEAD`**：`8e0e0442e28725773ae5ec563b5f4191e8b22caf`
- **当前 `origin/main` 指向**：`8e0e0442e28725773ae5ec563b5f4191e8b22caf`（本地分支切自 `origin/main` 最新提交，尚无新 commit）

### 1.2 当前工作区状态（`git status --short` 实测快照）
工作区**非干净**，包含上一轮未提交的升级改动、审计报告及 4 个测试副产物修改，必须逐项识别保护，严禁盲目 `git checkout` / `git reset` / `git clean`：

| 状态 | 路径 | 归属与来源判定 | Phase 0–10 处置策略 |
| :---: | :--- | :--- | :--- |
| `M` | `apps/forge_harness/__init__.py` | 上一轮 Stage E 新增导出（未提交） | 列入本轮整改白名单 |
| `M` | `apps/forge_harness/hitl_gates.py` | 上一轮 Stage E 状态机扩展（含 RT-01/04 待修缺陷） | 列入本轮整改白名单 |
| `M` | `apps/forge_harness/isolation.py` | 上一轮 Stage E 陈旧锁扩展（含 RT-05 待修缺陷） | 列入本轮整改白名单 |
| `M` | `artifacts/phase14/visual_baseline/visual_regression_gate_last_run.json` | 上一轮全量 `pytest` 运行自动刷新 `checked_at` 时间戳（单行 diff） | Phase 8 核验确认无用户修改后精确恢复并防测试再次污染 |
| `M` | `artifacts/phase15/content_agent_ledger.json` | 上一轮全量 `pytest` 运行自动刷新 `timestamp_utc`（单行 diff） | Phase 8 核验确认无用户修改后精确恢复并防测试再次污染 |
| `M` | `artifacts/phase_d7/repo_release_audit.json` | 上一轮运行 `repo_release_audit.py` 自动刷新时间戳与扫描计数 | Phase 8 按需更新或恢复并记录审计证据 |
| `M` | `artifacts/phase_d7/repo_release_audit.md` | 同上 | 同上 |
| `??` | `apps/forge_harness/unified_balance_loop.py` | 上一轮 Stage E 新增统一闭环主文件（含 RT-01..08 待修缺陷） | 列入本轮整改白名单 |
| `??` | `scripts/run_unified_balance_loop.py` | 上一轮 Stage E 新增 CLI 入口 | 列入本轮整改白名单 |
| `??` | `tests/test_95plus_unified_balance_loop.py` | 上一轮 Stage E 新增 11 项测试 | 列入本轮整改白名单（只增强断言与新增用例，不删改降标） |
| `??` | `artifacts/phase_d9_unified_loop/` | 上一轮 CLI 演示运行产物 | 保留历史证据目录，新验收输出使用独立时间戳/子目录或明确版本归档 |
| `??` | `docs/upgrade_95plus/` | 上一轮 Stage A–F 升级文档（10 份） | 保留审计记录；需修订的口径在 Phase 9 同步 |
| `??` | `docs/red_team_audit/` | 上一轮独立红队终审报告（6 份） | **只读保留，严禁覆写篡改历史红队证据** |

### 1.3 运行中进程、后台任务与文件锁核查
- **后台任务 (`manage_task`)**：`0` 个运行中任务。
- **后台子智能体 (`manage_subagents`)**：`0` 个活跃子智能体。
- **系统进程扫描**：`UnrealEditor*` = `0`，`RiftEchoes*` = `0`，`python.exe` (`uvicorn` / `pytest` / `aegis`) = `0`。
- **锁文件扫描**：仓库业务锁 `.aegisforge.lock`、`data/releases/active_release.lock`、`artifacts/phase_d9_unified_loop/.unified_loop.lock` 均**不存在（0 残留）**。（仅检出两个无关第三方静态空锁：`.git/cursor/crepe/build.lock` 与 `RawAssets/KayKit/.../.git/shallow.lock`，严禁触碰。）

### 1.4 正式 Release 指针与视觉保护基线核查
- **正式默认 Release 指针 (`data/releases/active_release.json`)**：
  - `active_release_id`: `"rel_m1_copy_aligned_v1"`
  - `content_version`: `"1.0.1-copy-aligned"`
  - `bundle_sha256`: `3e6fb492dfe528dfbe1ff07bfdddabc3476c7622fd779e739e5deb6683b96853`
  - `manifest_sha256`: `8f58cb6b181531e1edb2856ad77c6f36ffbdd1c4860d540c9504093460a91bc9`
- **视觉保护基线**：
  - Tag `refs/tags/visual-baseline-approved` → `478236220c5a5a815e1b93e7e6b7e8d328fa3c90`
  - Branch `refs/heads/backup/phase13-visual-baseline-d81a44a` → `d81a44a027b05459450638fa2aaefc9dd4e4576a`
  - 视觉清单 `artifacts/phase14/visual_baseline/visual_baseline_sha256_manifest.json`（46,068 bytes，完好未改）

### 1.5 模块真实路径核对（防重复造轮子声明）
任务书第 2.1 节提及的逻辑组件在当前仓库中的**真实权威路径**如下（严禁在 `apps/forge_harness/` 下重复新建同名副本）：
- `ContentReleaseManager` → `apps/forge_backend/game_data/release/release_manager.py`
- `RuntimeContentRegistry` → `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/runtime_release_adapter.py`
- 完整 8 策略 Paired CRN 与统计置信区间 → `apps/forge_backend/game_data/balance/phase14_eight_bot_benchmark.py`、`six_policy_crn.py`、`crn_simulator.py`、`statistics.py`

---

## 二、受保护冻结文件与候选修改白名单基线 SHA-256 清单

### 2.1 绝对冻结保护名单（全程严禁修改，收工逐一复核哈希一致）
| 保护类别 | 仓库相对路径 | Phase 0 基线 SHA-256 |
| :--- | :--- | :--- |
| UE5 核心地图 1 | `ue5_rift_echoes/Content/RiftTable/Maps/L_LanruoCourtyard_VS.umap` | `576E57E18CCE6BA05672DBB6A31BAA669BC9883092ABFADB48B057BC8905760E` |
| UE5 核心地图 2 | `ue5_rift_echoes/Content/RiftTable/Maps/L_RiftTable_Main.umap` | `8A9F9EB12F493A6E77401829DAD716BDDF74C67FC8D321773CD9DE5AA7FFDF4F` |
| 共享战斗内核 | `apps/liaozhai_combat_kernel/resolver.py` | `19E0B3946195A19E30D6C6BEC6307F7638FE86ED757A4877924DCAB248709A2A` |
| 剑胚四相内核 | `apps/liaozhai_combat_kernel/sword_forge.py` | `E1C13D9D01D14C75AD18E5570022BD5E50C8618BF2C678D6EBF18D6ED75AD0DB` |
| 正式默认 Release | `data/releases/active_release.json` | `037A0FCA6EBD850622084154F24D51D456F59BACCD63673062497D4AC19DF65A` |
| 视觉基线哈希表 | `artifacts/phase14/visual_baseline/visual_baseline_sha256_manifest.json` | `4D6AB7A053A8E0970539886DD12BB8F0C359C40955B84CC08B9C12BBBDDD5F17` |
| 发布管理器核心 | `apps/forge_backend/game_data/release/release_manager.py` | `F339497E76B255B14AF0B1BF8AC69BD7B8838A54DDDF640AA1A78E38A66AFAEA` |
| UE5 纯标准库加载器 | `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/runtime_release_adapter.py` | `CC21E948B8C55A20FB2C7CD896B60C969D2D1161AEE17B9C92B8677DFE529EA0` |
| 既有 387 项单测 | `tests/test_*.py`（除 `test_95plus_unified_balance_loop.py` 外的 57 个历史测试文件） | 严禁删改或降低任何既有断言 |
| 对外正式简历 | `D:\Workspace\Resume_v2_Audit_Package\*` & `D:\Workspace\Resume_v3_95plus_Package\RESUME_FINAL.*` | **严禁自动覆盖**（仅在 `docs/reliability_remediation/RESUME_EVIDENCE_UPDATE.md` 输出修订建议） |

### 2.2 本轮候选修改文件基线 SHA-256（修改前快照）
| 整改阶段 | 仓库相对路径 | Phase 0 基线 SHA-256 |
| :---: | :--- | :--- |
| Phase 1, 3 | `apps/forge_harness/hitl_gates.py` | `1319B440683A1AB017FDBF2BFA128DABA76EE6EC3B48D0DA8B94B7BBA5019FB6` |
| Phase 1–7 | `apps/forge_harness/unified_balance_loop.py` | `F2CAE0CBDA4FA8A664D6AA5B958383FE9B4F35ACB2504871F9143475EE9B5164` |
| Phase 2 | `apps/forge_harness/model_router.py` | `4499BF5EBCFC2ACA333459E068C2C467EB7353CC23EB9219CB1EAC8B1665A1D6` |
| Phase 4, 5 | `apps/forge_harness/isolation.py` | `BD08BE34A621BC37C8A9DB7C26303046BF1D95A2E682B0D492B48E3E0C53BD02` |
| Phase 1–6 | `apps/forge_harness/__init__.py` | `10230D3B92BF327D57B9B6200F26A21D3951725E3470E737BC5FFB5B30D6D95A` |
| Phase 1, 6, 7 | `scripts/run_unified_balance_loop.py` | `676AF5D7738564A95C4F26A33D6E968125D6619F81BCC56A671F6450B1B2B5E5` |
| Phase 1–7 | `tests/test_95plus_unified_balance_loop.py`（及新增专项测试文件 `tests/test_reliability_remediation_*.py`） | `7E3F27A90457777BAE42F87423D456283A18AE12E1C0F8988E8436DF006F66AE` (`7E3F27A9...`) |
| Phase 8 | 4 个测试副产物文件（核实后恢复）：<br>- `artifacts/phase14/visual_baseline/visual_regression_gate_last_run.json`<br>- `artifacts/phase15/content_agent_ledger.json`<br>- `artifacts/phase_d7/repo_release_audit.json`<br>- `artifacts/phase_d7/repo_release_audit.md` | `C78472B6...`<br>`91CFC68E...`<br>`F432259A...`<br>`3495B3E9...` |
| Phase 9 | `README.md`、`docs/upgrade_95plus/*`（状态同步与真实链接修订） | `F648BFC7...` / `C043D4A9...` |

---

## 三、统一闭环 16 步完整调用链追踪（现状诊断基线）

以下按当前磁盘代码逐函数还原全部 16 个步骤的真实执行行为与缺陷位置：

### Step 1：请求构造
- **函数入口**：`scripts/run_unified_balance_loop.py:main()` (`L31-62`) → `BalanceLoopRequest(...)` (`apps/forge_harness/unified_balance_loop.py:L306-314`)
- **实际调用者**：CLI 命令行用户或测试套件直接构造 `BalanceLoopRequest`
- **输入与输出**：输入 CLI 参数（`--output-dir`, `--provider`, `--request-id`, `--seeds`, `--verify-rollback`）；输出 `BalanceLoopRequest` dataclass 实例
- **状态变化**：无持久化状态变化；`UnifiedBalanceClosedLoop.__init__()` (`L349-393`) 若发现沙盒无指针会自动初始化 `rel_sandbox_baseline_v0`
- **持久化位置**：首次初始化时写入 `<work_dir>/sandbox_releases/snapshots/rel_sandbox_baseline_v0/*`、`active_release.json`、`release_audit.jsonl`
- **可能的异常**：`ReleaseNotFoundError`（源快照缺失）、`OSError`
- **外部副作用**：在 `<work_dir>/sandbox_releases` 创建初始沙盒基线文件（不影响正式 `data/releases/`）
- **当前测试覆盖**：`test_95p_01`..`11` 全覆盖；**缺陷**：CLI 在 `L52-53` 硬编码了 `_approve` 自动返回 `"APPROVE"`，缺少显式人工交互/待审批挂起模式（违反自动批准红线风险，需改为显式 `--approval-mode pending|approve|reject` 且默认 `pending`！）

### Step 2：`request_id` 生成与幂等检查
- **函数入口**：`UnifiedBalanceClosedLoop.execute()` (`L431-436`) → `_load_idempotency()` (`L395-398`)
- **实际调用者**：`run_unified_balance_loop.py:L63` 或测试代码
- **输入与输出**：输入 `req.request_id`；若命中字典键则返回 `BalanceLoopResult(status="IDEMPOTENT_REPLAY", idempotent_replay=True)`
- **状态变化**：命中时直接短路返回，未命中继续
- **持久化位置**：`<work_dir>/idempotency_ledger.json`
- **可能的异常**：`json.JSONDecodeError`（若文件半写损坏将直接崩溃，无恢复机制）
- **外部副作用**：只读本地 JSON
- **当前测试覆盖**：`test_95p_05`（仅测单线程串行重复）；**红队缺陷 (`RT-04`)**：① 位于 `FileLockGuard`（`L449`）**之外**，双进程并发存在 TOCTOU 穿透；② 未校验相同 `request_id` 的请求 `payload_hash` 是否被篡改；③ 所有瞬时失败（如 `FAILED_LLM` 超时）均在 `L533` 永久写入幂等表，阻断合法重试。

### Step 3：执行锁获取
- **函数入口**：`FileLockGuard.__enter__()` → `acquire()` (`apps/forge_harness/isolation.py:L133-171`) → `_try_recover_stale_lock()` (`L89-131`)
- **实际调用者**：`UnifiedBalanceClosedLoop.execute()` (`L449-456`)
- **输入与输出**：输入 `self.lock_path` (`.unified_loop.lock`)、`owner`、`stale_ttl_seconds`；成功获取置 `self.acquired=True`，冲突抛 `LockAcquisitionError`
- **状态变化**：在磁盘原子创建 `.unified_loop.lock`（`os.O_CREAT | os.O_EXCL | os.O_WRONLY`）
- **持久化位置**：`<work_dir>/.unified_loop.lock`
- **可能的异常**：`LockAcquisitionError`、`OSError`
- **外部副作用**：创建/删除本地锁文件
- **当前测试覆盖**：`test_d7_01`、`test_95p_09`（单进程死 PID 模拟）；**红队缺陷 (`RT-05`)**：① Windows `_is_pid_alive()` (`L49-62`) 未检查 `ERROR_ACCESS_DENIED (5)`，把无权限访问的活进程误判为死亡；② 未校验进程创建时间防 PID 重用；③ `release()` (`L173-179`) 未核验锁文件所有权（`lock_id` / `pid`）即直接 `unlink()`，且写入锁文件未 `os.fsync(fd)`。

### Step 4：Read-before-Write 快照
- **函数入口**：`ReadBeforeWriteSnapshot.capture_before_write()` (`apps/forge_harness/isolation.py:L213-224`)
- **实际调用者**：`UnifiedBalanceClosedLoop.execute()` (`L462-465`)
- **输入与输出**：输入沙盒当前基线 3 个 JSON 路径；输出 `FileStateRecord(path, exists, size_bytes, sha256, captured_at_utc)`
- **状态变化**：仅存入内存字典 `rbw._snapshots`
- **持久化位置**：未持久化（仅在 `result.steps` 记录数量 `3`）
- **可能的异常**：`OSError`
- **外部副作用**：只读计算 SHA-256
- **当前测试覆盖**：`test_d7_01` 测了独立类，但统一闭环中无越权/漂移拦截测试；**红队缺陷 (`RT-06`)**：闭环后续所有文件写入均**未调用** `assert_ready_for_write()` 或 `write_text_checked()`，快照形同虚设。

### Step 5：Provider 选择与路由层级判定
- **函数入口**：`run_unified_balance_loop.py:L46-50`（选择 `FakeDeterministicBalanceProvider` vs `OpenAICompatibleBalanceProvider`）+ `ThreeTierModelRouter.route()` (`apps/forge_harness/model_router.py:L97-115`)
- **实际调用者**：CLI `main()` 与 `UnifiedBalanceClosedLoop.execute()` (`L501-522`)
- **输入与输出**：输入 `role="DesignBalanceAgent"`, `step_kind="balance_reasoning"`, `consecutive_failures`；输出 `ModelTierSpec`（默认 `L2_MAIN`，连续失败 >=2 次或手动指定升 `L3_FLAGSHIP`）
- **状态变化**：内存选择 `chosen_tier`
- **持久化位置**：随最终 Trace 落盘
- **可能的异常**：`ValueError`（未知角色）
- **外部副作用**：无
- **当前测试覆盖**：`test_d7_05`、`test_95p_08`

### Step 6：预算预留（当前缺失前置预留！）
- **函数入口**：当前**无前置函数**；仅在模型返回后调用 `ThreeTierModelRouter.authorize_and_record()` (`model_router.py:L117-159`，被 `unified_balance_loop.py:L555` 调用)
- **实际调用者**：`UnifiedBalanceClosedLoop.execute()` (`L555`)
- **输入与输出**：输入实际返回的 `p_tok`, `c_tok`；若累计超 `$0.50` 抛 `BudgetExceededError`
- **状态变化**：更新内存字典 `self._task_spend_usd[task_id]`
- **持久化位置**：**仅进程内内存字典**（无跨进程持久化账本！）
- **可能的异常**：`BudgetExceededError`
- **外部副作用**：无
- **当前测试覆盖**：`test_95p_08`（未断言 `provider.call_count == 0`）；**红队缺陷 (`RT-03`)**：① 先调模型后查预算，无法阻断当次真实 API 扣费；② 纯内存记账，多进程并发完全无原子预算锁；③ 超时未知计费场景无 `BILLING_UNKNOWN` 冻结处理。

### Step 7：模型调用
- **函数入口**：`FakeDeterministicBalanceProvider.generate()` (`unified_balance_loop.py:L103-132`) 或 `OpenAICompatibleBalanceProvider.generate()` (`L151-168`)
- **实际调用者**：`UnifiedBalanceClosedLoop.execute()` (`L525`)
- **输入与输出**：输入 `messages`, `attempt`；输出 `{"content": str, "prompt_tokens": int, "completion_tokens": int}`
- **状态变化**：捕获异常时置 `result.status = "FAILED_LLM"`
- **持久化位置**：失败时写 Trace 与 `idempotency_ledger.json`
- **可能的异常**：`TimeoutError`、`httpx.HTTPError`、`RuntimeError`（未配 Key）
- **外部副作用**：`real_llm` 模式下发起外部 HTTPS POST `/chat/completions`（计费副作用）；`fake_deterministic` 无外部副作用
- **当前测试覆盖**：`test_95p_02`（Fake 抛 `TimeoutError`）；`OpenAICompatibleBalanceProvider` 本轮 `NOT_RUN` 且未传 `max_tokens` 硬上限参数。

### Step 8：安全检查
- **函数入口**：`SecurityGuard.check_output_for_secrets()` (`apps/forge_harness/security_guard.py:L138-146`)
- **实际调用者**：`UnifiedBalanceClosedLoop.execute()` (`L542`)
- **输入与输出**：输入 `raw_text`；输出 `SecurityDecision(allowed, rule_id, code, reason)`
- **状态变化**：命中密钥正则时置 `result.status = "FAILED_SECURITY"` 并中止
- **持久化位置**：Trace 文件（需注意防止把含密钥的 `raw_text` 原样写进日志！）
- **可能的异常**：无（Fail-Closed 返回 `allowed=False`）
- **外部副作用**：无
- **当前测试覆盖**：`test_d7_06` 覆盖 `SecurityGuard`，但 `test_95plus_unified_balance_loop.py` 尚未单独测统一闭环内的密钥拦截分支与路径越界拦截。

### Step 9：Patch Validator（确定性规则门禁与 Reflexion 回注）
- **函数入口**：`_extract_json_object()` (`phase14_balance_agent.py:L513`) + `BalancePatchValidator.validate()` (`phase14_balance_agent.py:L94-225`)
- **实际调用者**：`UnifiedBalanceClosedLoop.execute()` (`L570-628`)
- **输入与输出**：输入 `BalancePatchProposal`；输出带 `validation_status` (`VALIDATED` 或 `REJECTED_*`) 的提案对象
- **状态变化**：未通过时 `consecutive_failures += 1`，向 `messages` 追加 `[Reflexion]` 错误提示进入下一轮；耗尽 `max_attempts` 置 `status = "FAILED_VALIDATION"`
- **持久化位置**：写入 `result.rejection_codes`、`result.steps` 与最终 Trace
- **可能的异常**：`CanonicalGameDataBundle.model_validate` (`ValidationError` at `L646`)
- **外部副作用**：无（纯内存拷贝校验）
- **当前测试覆盖**：`test_95p_03`（非法 JSON 自愈与耗尽）、`test_95p_04`（0 费无限循环 + Boss HP 越界）

### Step 10：共享游戏内核 CRN 评估
- **函数入口**：`run_paired_crn_kernel_eval()` (`unified_balance_loop.py:L171-303`) → 调用 `apps/liaozhai_combat_kernel/resolver.py:resolve_card_on_target` & `apply_damage_to_enemy` + `sword_forge.py:SwordForgeState`
- **实际调用者**：`UnifiedBalanceClosedLoop.execute()` (`L652-653`)
- **输入与输出**：输入基线/候选 `cards` 与 `waves`、`num_seeds`；输出 `win_rate`, `avg_end_hp_ratio`, `avg_turns`, `total_damage_dealt`, `elapsed_ms`
- **状态变化**：记录 `result.crn_before`、`result.crn_after`
- **持久化位置**：最终 Trace 与 Summary JSON
- **可能的异常**：内核参数异常
- **外部副作用**：无
- **当前测试覆盖**：`test_95p_01`；**红队缺陷 (`RT-07`)**：① 仅跑 2 波简化随机抽牌，CLI 实跑前后 `win_rate` 均为 `0.0`，无置信区间与多策略分布；② **完全没有根据 CRN 退化程度拒绝晋升 Release 的门禁逻辑**（哪怕候选包把胜率改崩也会继续走到 HITL/发布！）。

### Step 11：HITL 审批门禁
- **函数入口**：`HITLGateController.request_gate()` / `approve()` / `reject_for_rework()` / `require_approved()` (`apps/forge_harness/hitl_gates.py:L64-138`)
- **实际调用者**：`UnifiedBalanceClosedLoop.execute()` (`L668-698`)
- **输入与输出**：对 `GATE_2_BRANCH_MERGE` 与 `GATE_3_RELEASE_PUBLISH` 依次请求并检查 `APPROVED` 状态
- **状态变化**：`PENDING_APPROVAL` → `APPROVED` 或 `REJECTED_REWORK`
- **持久化位置**：`<work_dir>/hitl_checkpoint.json`
- **可能的异常**：`ApprovalRequiredError`、`ReconciliationRequiredError`
- **外部副作用**：改写 `hitl_checkpoint.json`
- **当前测试覆盖**：`test_d7_04`, `test_95p_06`, `test_95p_07`；**红队缺陷 (`RT-01` & `RT-04`)**：`request_gate()` 无条件覆写已有 `UNKNOWN_PENDING_RECONCILIATION` / `IN_PROGRESS` 状态；`_save()` 非原子写盘且无并发保护。

### Step 12：候选 Release 发布
- **函数入口**：`HITLGateController.mark_execution_started()` (`L701`) → `ContentReleaseManager.create_draft_release()` / `validate_release()` / `approve_release()` / `publish_release()` (`release_manager.py:L245-530`，被 `unified_balance_loop.py:L715-737` 调用)
- **实际调用者**：`UnifiedBalanceClosedLoop.execute()` (`L700-745`)
- **输入与输出**：输入内存候选 `cand_cards/bestiary/events` 与 `cand_release_id`；输出不可变快照目录及更新后的沙盒 `active_release.json` 指针
- **状态变化**：沙盒 Release 状态 `DRAFT → VALIDATED → APPROVED → PUBLISHED`，沙盒指针原子切换
- **持久化位置**：`<work_dir>/sandbox_releases/snapshots/<cand_release_id>/*`、`active_release.json`、`release_audit.jsonl`
- **可能的异常**：`ReleaseAlreadyExistsError`、`ReleaseConflictError`、`ReleaseStateError`、`OSError`
- **外部副作用**：在沙盒目录落盘新 Release 快照并切换沙盒活跃指针
- **当前测试覆盖**：`test_95p_01`, `test_95p_07`；**红队缺陷 (`RT-08`)**：① `cand_release_id = f"rel_cand_{run_id}"` 绑定随机 `run_id` 而非确定性发布幂等键；② `mark_execution_started()` 未把主状态 `status` 迁出 `APPROVED`；③ 若 `publish_release()` 刚成功落盘、进程在 `L768 mark_execution_completed()` 前崩溃，本地仍处于 `APPROVED / IN_PROGRESS`，重启后缺乏发布侧幂等核验与自动转 `UNKNOWN` 保护，存在重复发布风险！

### Step 13：Runtime Content Registry 加载校验
- **函数入口**：`RuntimeContentRegistry.load_active_release()` (`runtime_release_adapter.py:L926-1080`)
- **实际调用者**：`UnifiedBalanceClosedLoop.execute()` (`L748-749`)
- **输入与输出**：输入 `releases_root=self.sandbox_releases_root`；输出 `ReleaseLoadResult`（含 `ok`, `error_code`, `manifest_sha256`, `bundle_sha256`, `card_count`, `timing`）
- **状态变化**：校验成功则调用 `hitl.mark_execution_completed()` (`L768`) 并置 `status="PUBLISHED_VERIFIED"`；失败则自动调用 `mgr.rollback_to_release(base_release_id)` (`L760`)
- **持久化位置**：结果记入 Trace（若触发回滚则更新沙盒 `active_release.json` 与 `release_audit.jsonl`）
- **可能的异常**：内部捕获 `ReleaseVerificationError` 返回 `ok=False`
- **外部副作用**：在外部 CPython 3.12 进程内只读校验文件（**无 UE5 引擎进程参与**）
- **当前测试覆盖**：`test_95p_01`, `test_m2_ue5_runtime_adapter.py`；**红队缺陷 (`RT-02`)**：结果字段被命名为 `ue5_loader_verified=True`，混淆了“外部 Python 离线适配器校验（A+B 层）”与“UE 5.9 进程内运行时验证（C/D/E 层）”。

### Step 14：Trace 持久化与幂等落盘
- **函数入口**：`UnifiedBalanceClosedLoop._write_trace()` (`L403-415`) & `_save_idempotency()` (`L399-402`)
- **实际调用者**：`execute()` 各退出分支（`L532`, `L548`, `L565`, `L625`, `L685`, `L694`, `L711`, `L743`, `L764`, `L775`）
- **输入与输出**：输出 `<work_dir>/traces/unified_run_<run_id>.json` 并更新 `idempotency_ledger.json`
- **状态变化**：赋值 `result.trace_path`
- **持久化位置**：`<work_dir>/traces/*.json`、`<work_dir>/idempotency_ledger.json`
- **可能的异常**：`OSError`
- **外部副作用**：写本地 JSON 文件
- **当前测试覆盖**：`test_95p_01`；**红队缺陷 (`RT-04`)**：① 先序列化 `result.to_dict()` 后赋 `result.trace_path`，导致落盘 JSON 内 `"trace_path": null`；② 非原子 `write_text()` 写盘。

### Step 15：失败恢复与人工对账
- **函数入口**：`HITLGateController.mark_unknown_crash()` (`hitl_gates.py:L174-191`) & `reconcile_unknown()` (`L193-235`)
- **实际调用者**：`execute()` 异常分支 (`L703`, `L739`) 与外部人工/运维调用 `reconcile_unknown()`
- **输入与输出**：`reconcile_unknown` 接收 `outcome in {"CONFIRMED_COMPLETED", "CONFIRMED_ROLLED_BACK"}`
- **状态变化**：`UNKNOWN_PENDING_RECONCILIATION` → `EXECUTED` 或 `ROLLED_BACK_READY_FOR_RETRY`
- **持久化位置**：`<work_dir>/hitl_checkpoint.json`
- **可能的异常**：`ApprovalRequiredError`、`ValueError`
- **外部副作用**：改写 checkpoint JSON
- **当前测试覆盖**：`test_95p_07`（部分）；**红队缺陷 (`RT-01` & `RT-08`)**：① 对账函数不校验磁盘真实发布证据（无快照哈希/指针核对，纯凭调用者传字符串）；② 无证据不足时保持 `UNKNOWN` 的分支；③ 未与 `UnifiedBalanceClosedLoop` 形成独立对账入口 `loop.reconcile_request(...)`。

### Step 16：确定性回滚
- **函数入口**：`UnifiedBalanceClosedLoop.rollback_to_baseline()` (`L779-794`) → `ContentReleaseManager.rollback_to_release()` (`release_manager.py:L532-596`)
- **实际调用者**：`scripts/run_unified_balance_loop.py:L66`（当传 `--verify-rollback` 时）或 `execute()` L760 自动回滚
- **输入与输出**：输入目标 `BASELINE_RELEASE_ID`；原子切换沙盒 `active_release.json` 并用 `RuntimeContentRegistry` 复核
- **状态变化**：沙盒 `active_release.json` 的 `switch_type` 变为 `"ROLLBACK"`，`active_release_id` 切回 `rel_sandbox_baseline_v0`
- **持久化位置**：`<work_dir>/sandbox_releases/active_release.json`、`release_audit.jsonl`
- **可能的异常**：`ReleaseConflictError`、`ReleaseStateError`
- **外部副作用**：仅回滚沙盒活跃指针（历史候选快照目录保留作不可变审计记录，不删除；不回滚外部已产生 API 账单；不自动刷新独立运行中的 UE5 进程内存）
- **当前测试覆盖**：`test_95p_10`

---

## 四、Phase 0 基线结论

1. 仓库所有冻结资产（两张 `.umap`、`resolver.py`、`sword_forge.py`、正式 `active_release.json`、视觉基线 Tag/Branch/Manifest）**100% 完好无损**，无运行中冲突进程或残留业务锁。
2. 统一闭环全部 16 步调用链及 `RT-01`–`RT-08` 的精确根因与代码位置已完全锁定，无需触碰任何受保护模块即可在最小白名单范围内完成高可靠整改。
