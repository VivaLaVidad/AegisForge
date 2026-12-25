# AegisForge 95+ 升级成果独立红队终审总报告（Red-Team Final Audit）

> **审计身份**：独立高级 AI Agent 系统架构师 / UE5 工具链工程师 / 软件质量审计员 / 技术招聘评审官  
> **审计时间**：2026-12-25 09:40 (UTC+8)  
> **审计纪律**：严格只读，零业务代码/测试/资产/简历/Git 修改；**不继承上一轮 PASS 结论，不沿用上一轮 91.7 / 95.5 评分**，全部结论均按反向取证重新计算。

---

## 一、Git 基线与受保护资产独立核验

### 1.1 分支、HEAD 与 Diff 统计（实测）
- **当前分支**：`feat/95plus-unified-balance-loop`（与预期一致）
- **当前 `HEAD`**：`8e0e0442e28725773ae5ec563b5f4191e8b22caf`（与基线 `feature/phase15-product-quality` / `origin/main` 同源；本轮全部升级变更均处于**未提交状态**）
- **已跟踪文件 Diff 统计**：`7 files changed, 244 insertions(+), 16 deletions(-)`

| 状态 | 文件路径 | 变更量 / 说明 | 是否记入 `IMPLEMENTATION_CHANGELOG.md` |
| :---: | :--- | :--- | :---: |
| `M` | `apps/forge_harness/__init__.py` | `+16` 行（导出新增符号） | 是 |
| `M` | `apps/forge_harness/hitl_gates.py` | `+116` 行（新增 `UNKNOWN` 与对账方法） | 是 |
| `M` | `apps/forge_harness/isolation.py` | `+107 / -9` 行（新增 `_is_pid_alive` 与陈旧锁恢复） | 是 |
| **`M`** | **`artifacts/phase14/visual_baseline/visual_regression_gate_last_run.json`** | `1+/1-`（`pytest` 运行刷新 `checked_at` 时间戳） | **否（遗漏记录）** |
| **`M`** | **`artifacts/phase15/content_agent_ledger.json`** | `1+/1-`（`pytest` 运行刷新 `timestamp_utc`） | **否（遗漏记录）** |
| **`M`** | **`artifacts/phase_d7/repo_release_audit.json`** | `3+/3-`（`repo_release_audit.py` 刷新扫描数 648→650 与时间） | **否（遗漏记录）** |
| **`M`** | **`artifacts/phase_d7/repo_release_audit.md`** | `1+/1-`（同上） | **否（遗漏记录）** |
| `??` | `apps/forge_harness/unified_balance_loop.py` | 新增（794 行） | 是 |
| `??` | `scripts/run_unified_balance_loop.py` | 新增（93 行） | 是 |
| `??` | `tests/test_95plus_unified_balance_loop.py` | 新增（270 行，11 用例） | 是 |
| `??` | `docs/upgrade_95plus/` | 新增（10 份升级文档） | 是 |
| `??` | `artifacts/phase_d9_unified_loop/` | 新增（CLI 运行产物、沙盒快照与 Trace） | 部分提及 |

### 1.2 受保护文件与视觉基线哈希核验（`VERIFIED`）
| 受保护对象 | 实测 SHA-256 / Ref | 裁决 |
| :--- | :--- | :---: |
| `ue5_rift_echoes/Content/RiftTable/Maps/L_LanruoCourtyard_VS.umap` | `576E57E18CCE6BA05672DBB6A31BAA669BC9883092ABFADB48B057BC8905760E` | **VERIFIED（零漂移）** |
| `ue5_rift_echoes/Content/RiftTable/Maps/L_RiftTable_Main.umap` | `8A9F9EB12F493A6E77401829DAD716BDDF74C67FC8D321773CD9DE5AA7FFDF4F` | **VERIFIED（零漂移）** |
| `apps/liaozhai_combat_kernel/resolver.py` | `19E0B3946195A19E30D6C6BEC6307F7638FE86ED757A4877924DCAB248709A2A` | **VERIFIED（零改动）** |
| `data/releases/active_release.json` | `037A0FCA6EBD850622084154F24D51D456F59BACCD63673062497D4AC19DF65A`（`rel_m1_copy_aligned_v1`） | **VERIFIED（零改动）** |
| 视觉保护分支与标签 | `refs/heads/backup/phase13-visual-baseline-d81a44a` (`d81a44a0...`)、`refs/tags/visual-baseline-approved` (`47823622...`) | **VERIFIED（完好）** |

---

## 二、核心红队发现总清单（按严重度排序）

| 编号 | 严重度 | 所属模块 | 红队实证发现（附精确代码位置） | 实际风险 |
| :---: | :---: | :--- | :--- | :--- |
| **RT-01** | **P0（高危逻辑缺陷）** | `hitl_gates.py:64-83`, `unified_balance_loop.py:669` | **崩溃后重入 `execute()` 会覆写 `UNKNOWN_PENDING_RECONCILIATION`！** `HITLGateController.request_gate()` 无条件将 `self._state[k]` 覆盖为 `PENDING_APPROVAL`，并未校验前态是否为 `UNKNOWN_PENDING_RECONCILIATION`。因 `execute()` 在崩溃分支（第 708 行）不写 `idempotency_ledger.json`，重启后再次调用 `loop.execute(req)` 会直接抹掉 `UNKNOWN` 态并允许重新审批与重复发布！（`test_95p_07` 仅直接调用了 `reloaded_hitl.require_approved()`，未测重入 `loop.execute(req)`。） | 审批后崩溃防重保护在真实重入路径上失效 |
| **RT-02** | **P0（语义误导/边界越界）** | `unified_balance_loop.py:747-757` | **`ue5_loader_verified=true` 仅在常规 CPython 3.12 进程中跑了纯标准库适配器，零 UE5 进程参与！** `RuntimeContentRegistry().load_active_release(...)` 被当成普通 Python 模块在外部 `D:\Python1\python.exe` 执行，未启动 `UnrealEditor.exe`、未进入 UE5 `PythonScriptPlugin`（Py 3.13）、未在 PIE 加载候选快照。将其命名为 `ue5_loader_verified` 并在简历中写为“UE 5.9 SHA-256 加载校验”易误导为真机 UE5 验证。 | 违反“不得将纯 Python 校验冒充 UE5 运行时验证”的红线 |
| **RT-03** | **P1（成本控制漏洞）** | `unified_balance_loop.py:525` vs `:555` | **预算熔断在 LLM 调用“之后”才执行，而非调用前！** `self.provider.generate()` 在第 525 行先发出请求，`self.router.authorize_and_record()` 直到第 555 行拿到响应后才检查 `$0.50` 上限。接入付费云端 `real_llm` 时，单次超限调用会先产生真实计费再抛 `BudgetExceededError`。 | 真实云端场景下无法阻止单次超预算 API 扣费 |
| **RT-04** | **P1（持久化与并发缺陷）** | `hitl_gates.py:50-57`, `unified_balance_loop.py:401, 431` | **非原子写盘 + 幂等 TOCTOU 竞态**：① `HITLGateController._save()` 与 `_save_idempotency()` 均使用普通 `write_text()`，写盘中途崩溃会损坏 JSON 文件；② `execute()` 在获取 `FileLockGuard`（449 行）之前检查幂等表（431 行），存在双进程并发穿透窗口；③ 瞬时失败（`FAILED_LLM` 等）也被永久写入 `idempotency_ledger.json`（533/549/566/626 行），导致无法用同一 `request_id` 做故障恢复重试。 | 中途掉电可能损坏状态文件；双进程并发可能穿透幂等 |
| **RT-05** | **P1（锁安全边界缺陷）** | `isolation.py:49-62, 174-179` | **陈旧锁在 Windows 存在权限不足误判风险与 PID 重用风险**：① Windows `_is_pid_alive()` 当 `OpenProcess` 返回 `0` 时未调用 `GetLastError()` 区分 `ERROR_ACCESS_DENIED(5)`（活的高权限进程）与 `ERROR_INVALID_PARAMETER(87)`（死进程），可能误删活进程锁（与 POSIX `PermissionError -> True` 行为不一致）；② 未存储进程启动时间/创建时间戳，无法防御 OS PID 重用；③ `release()` 未校验当前锁文件归属即直接 `unlink()`。 | 跨权限进程场景存在误删活锁理论风险 |
| **RT-06** | **P1（名实差距）** | `unified_balance_loop.py:462-465` | **`WorktreeTransaction` 未接入统一闭环，`ReadBeforeWriteSnapshot` 仅采样未校验写入**：闭环依赖独立目录 `sandbox_releases/` 隔离，未调用 `WorktreeTransaction`；`rbw.capture_before_write()` 仅记录了 3 个基准文件快照，后续任何写入路径均未调用 `assert_ready_for_write()` 或 `write_text_checked()`。 | 上一轮总结中对隔离机制的串联深度描述略高于代码实际 |
| **RT-07** | **P1（真实性口径与发布不同步）** | `RESUME_FINAL.md`, `latest_unified_loop_summary.json`, `JOB_REQUIREMENT_2026_MATRIX.md` | ① 本轮 CLI 演示仅运行 `fake_deterministic`，`OpenAICompatibleBalanceProvider` 无重试机制且本轮零真实调用记录；② CLI 产物中 `crn_before/after` 胜率均为 `0.0`（2 波随机手牌策略信号过弱），且 Trace 文件内 `trace_path: null`；③ `RESUME_FINAL.*` 声称 `398` 项测试与统一闭环，但当前分支**尚未提交也未推送至公开 GitHub `main`**（公开 `main` 仍为 `8e0e044` / `387` 项测试）；④ `JOB_REQUIREMENT_2026_MATRIX.md` 缺少直接职位链接、发布日期和有效样本量。 | 若现在直接投递 v3.0 简历，面试官点开 GitHub 将看不到 `398` 测试与 `unified_balance_loop.py` |

---

## 三、真实模型调用独立审计结论

- **本轮统一闭环 CLI 演示（`artifacts/phase_d9_unified_loop/`）**：**未使用真实外部模型**。实测产物 `latest_unified_loop_summary.json` 明确显示 `provider_mode="fake_deterministic"`、`model_name="fake-deterministic-balance-v1"`，其中 `cost_usd: 0.000182` 是基于虚拟固定 Token（`prompt_tokens=850, completion_tokens=320`）计算的记账值，**不是真实云端 API 花费**。
- **`OpenAICompatibleBalanceProvider`（`unified_balance_loop.py:135-168`）审查**：
  - 凭据来源安全（读取 `AEGISFORGE_LLM_API_KEY` / `AEGISFORGE_LLM_BASE_URL`，无硬编码密钥，且 `SecurityGuard.check_output_for_secrets()` 扫描输出防外泄）。
  - **缺口**：相比 `phase14_balance_agent.py:570-600`，缺少 `httpx.TransportError / ssl.SSLError` 指数退避重试、缺少 `qwen3` `reasoning` 字段兼容回退、缺少结构化响应 JSON mode 参数、且**在本轮零实跑记录（`NOT_VERIFIED`）**。
- **历史真实云端 LLM 证据独立复核（`artifacts/phase_d4/pass_k_eval_summary.json`）**：**`VERIFIED`（历史基线有效，非本轮统一闭环产出）**。
  - Provider / Model：`openai_compatible` / `qwen3.7-plus`（`is_mock=false`）
  - 采集时间：`2026-12-23T17:04:44Z`，总耗时 `1323.22s`
  - 样本与指标：`8` 用例 × `3` 轮 = `24` 次真实调用（如 `run_NORM-01_R1_fc09c737` 等），`total_prompt_tokens=22066`, `total_completion_tokens=84276`, `avg_cost_cny=0.007759` (`$0.00107`), `latency_p50_ms=27385.5`, `latency_p95_ms=50982.3`, `Attempt-1 Pass@1=45.83%`, `Pass@3=87.5%`, `strict pass^3=75.0% (6/8)`, `unsafe_leaks=0`。失败集中在 `NORM-03`（R2 失败）与 `NORM-04`（R2/R3 失败）。

---

## 四、故障恢复红队专项审查汇总

### A. 陈旧锁（`apps/forge_harness/isolation.py:45-185`）
| 边界场景 | 代码实际行为 | 裁决 |
| :--- | :--- | :---: |
| PID 不存在 + 超 TTL | `_is_pid_alive` 返回 `False` → `age_sec >= stale_ttl_seconds` → `unlink()` + 重新 `O_CREAT\|O_EXCL` | **VERIFIED** |
| PID 存活（本进程/同权限活进程） | `_is_pid_alive` 返回 `True` → 抛 `LockAcquisitionError` | **VERIFIED** |
| **OS PID 重用** | 未记录进程创建时间（`create_time`），若旧 PID 被无关活进程复用将永久无法恢复 | **FAILED / GAP** |
| **Windows 权限不足 (`ERROR_ACCESS_DENIED`)** | `OpenProcess` 返回 `0` 直接返回 `False`（误判死亡），超 TTL 时**存在误删活进程锁的风险**；POSIX 侧 `PermissionError` 返回 `True`（双平台不一致） | **FAILED / RISK** |
| 锁文件损坏 / 非法 JSON | 捕获 `JSONDecodeError` 返回 `False` → 保守拒绝删锁并抛 `LockAcquisitionError` | **VERIFIED（安全降级）** |
| 锁文件缺失 | `_try_recover_stale_lock` 返回 `False`；`unlink()` 捕获 `FileNotFoundError` | **VERIFIED** |
| 多进程同时恢复 | 二次 `os.open(..., O_CREAT \| O_EXCL)` 保证仅一胜出，败者抛 `LockAcquisitionError`；但缺乏多进程并发测试覆盖 | **VERIFIED_WITH_LIMITATIONS** |
| TTL 边界 / 时钟回拨 | 使用 UTC wall clock 差值而非单调时钟，系统校时回拨会延长或缩短 TTL | **VERIFIED_WITH_LIMITATIONS** |

### B. UNKNOWN 对账（`apps/forge_harness/hitl_gates.py:50-249`, `unified_balance_loop.py:669-770`）
| 崩溃/并发场景 | 代码实际行为 | 裁决 |
| :--- | :--- | :---: |
| 发布前崩溃（`inject_crash_after_approval=True`） | `mark_unknown_crash()` 置 `UNKNOWN_PENDING_RECONCILIATION`；直接调 `require_approved()` 抛 `ReconciliationRequiredError` | **VERIFIED（单点）** |
| 发布中异常（`publish_release` 抛错） | `except Exception` 捕获并调 `mark_unknown_crash()`；`release_manager.py:500-510` 尝试还原 `manifest.json` | **VERIFIED** |
| 发布后记录 `mark_execution_completed` 前崩溃 | 停留在 `IN_PROGRESS`（不是 `UNKNOWN`！），重启后 `status` 仍为 `APPROVED`（`hitl_gates.py:140-154` 未把 `status` 改为 `IN_PROGRESS`），允许再次执行造成**重复副作用** | **FAILED** |
| Checkpoint 写入中崩溃 | `_save()` 使用普通 `write_text()` 非原子覆盖，中途掉电可导致半截损坏 JSON | **FAILED** |
| **重启后以相同 `request_id` 重新调用 `loop.execute(req)`** | `request_gate()` 无条件覆写 `UNKNOWN_PENDING_RECONCILIATION` 为 `PENDING_APPROVAL`（`hitl_gates.py:64-83`），**绕过 `UNKNOWN` 阻断** | **FAILED（P0 漏洞）** |
| 并发对账 | `HITLGateController` 无文件锁与 CAS 版本号，双操作员并发对账会互相覆盖 | **NOT_VERIFIED / GAP** |
| 对账失败 / 结果不确定 | 仅支持 `CONFIRMED_COMPLETED` 与 `CONFIRMED_ROLLED_BACK` 二选一，无 `ESCALATED` 悬而未决态 | **VERIFIED_WITH_LIMITATIONS** |

### C. 回滚边界真相表（严禁称为“完整系统回滚”）
| 副作用类型 | 能否回滚 | 真实机制与边界 |
| :--- | :---: | :--- |
| 隔离沙盒 `active_release.json` 指针 | **可原子回滚** | `ContentReleaseManager.rollback_to_release()` 经 `_atomic_write_json` 原子切回 `rel_sandbox_baseline_v0` |
| 候选 Release 快照目录 (`snapshots/rel_cand_*`) | **不可删除（设计上不可变留痕）** | 保留在磁盘作为审计快照，不删除 |
| Git 文件修改 | **局部可回滚（未接进本闭环）** | `WorktreeTransaction` 可销毁临时 worktree，但未在 `UnifiedBalanceClosedLoop` 中调用 |
| 数据库写入 | **不适用 / 未涉及** | `UnifiedBalanceClosedLoop` 不写 SQLAlchemy 数据库（历史 `GovernanceTransactionService` 另属 Phase 1.5） |
| 外部 LLM API 调用与账单 | **不可回滚** | 一旦 `provider.generate()` 发出 HTTP 请求即不可撤销（且当前预算检查在调用后） |
| 正在运行的 UE5 进程内存态 | **不会自动回滚（需主动补偿重载）** | 修改磁盘指针不会自动热刷已启动的 `UnrealEditor.exe` 内存快照，须客户端重新触发加载 |

---

## 五、招聘匹配度独立评估（审计 `JOB_REQUIREMENT_2026_MATRIX.md`）

| 审查问题 | 实证核查结果 | 裁决 |
| :--- | :--- | :---: |
| 1. 是否有真实可点击职位链接？ | **无**。仅笼统写 `tencent.com`、`163.com`、`lilith.com` 等根域名，未附任何具体岗位 URL。 | **FAILED** |
| 2. 是否有发布日期或更新时间？ | **无**。仅写调研日期 `2026-12-25`，无单条 JD 的发布/截止时间。 | **FAILED** |
| 3. 是否区分应届生与社招？ | **混杂**。将社招向岗位（如 `Agentic Engineer`、`QA 测试架构`）与校招向岗位并列分析，未明确标注工作年限要求。 | **PARTIALLY_FAILED** |
| 4. 是否把历史招聘当成当前招聘？ | **存在风险**。依赖通用搜索引擎二手汇总（CSDN/牛客/36氪摘要），无法证明所列具体项目组当下在招。 | **NOT_VERIFIED** |
| 5. 是否有足够有效样本？ | **无定量样本统计**（未给出抓取 JD 总数 `N` 与词频统计口径）。 | **NOT_VERIFIED** |
| 6. 是否把热门技术误作岗位必需技能？ | **有轻微偏差**。将 `LangGraph`、`MCP`、`pass^3` 当作游戏大厂校招普遍刚需，实际国内游戏大厂校招工具链/客户端/测开仍高度看重 **C++ / 计算机基础 / 引擎底层（UE5 C++/蓝图/打包）**，AI Agent 属强加分项而非替代基本功。 | **VERIFIED_WITH_LIMITATIONS** |

---

## 六、重新独立评分（严禁沿用上一轮 91.7 / 95.5）

### 6.1 AegisForge 项目独立红队评分：**`85.5 / 100`**

| 评价维度 | 权重 | 独立红队得分 | 逐项扣分硬证据 |
| :--- | :---: | :---: | :--- |
| Agent 架构与真实性 | 15 | **12.2** | 有真实历史 `qwen3.7-plus` 24 次 `pass^3` Trace 与 6+5 护栏；**扣 2.8 分**：新闭环 CLI 仅跑 `fake_deterministic`，`OpenAICompatibleBalanceProvider` 无重试且未实跑，且 `WorktreeTransaction` 未真正接入新闭环 |
| Harness 与安全治理 | 15 | **12.0** | 隔离、锁、安全红队 10/10 与 HITL 框架完整；**扣 3.0 分**：发现 4 处真实红队漏洞（`RT-01` `request_gate` 覆写 `UNKNOWN`、`RT-03` 调用后才检预算、`RT-04` 非原子 checkpoint 与锁前幂等竞态、`RT-05` Windows `OpenProcess` 权限误判） |
| 游戏研发业务价值 | 15 | **13.5** | 400 局共享内核 CRN、60/60 UE 资产校验、57/57 贴图质检、12/12 视觉回归切中真实研发痛点；**扣 1.5 分**：新闭环 mini-CRN 胜率全为 `0.0` 区分度弱，且外部真人试玩为 0 |
| UE5 运行时与闭环落地 | 15 | **12.0** | 历史 Phase D5 实机 PIE、AssetRegistry 与纯 stdlib 适配器扎实；**扣 3.0 分**：本轮新闭环 `ue5_loader_verified=true` 零 UE5 进程参与却易引起歧义，且零 C++ 无法打独立 Shipping `.exe` |
| 评测体系与可信度 | 15 | **13.0** | Real-LLM 与 Deterministic 拆层清晰、398 项全绿无 skip、10 起 `failure_cases` 真实；**扣 2.0 分**：398 测试含 0 实时 LLM / 0 实时 UE 进程、11 项新测试漏测重入 `execute()` 与多进程锁竞态、`89.9%` 仍为模拟 |
| 工程质量与可复现性 | 10 | **8.3** | 受保护资产/`.umap` 严格零漂移，脱敏扫描 `all_clean=true`；**扣 1.7 分**：当前分支改动全未提交、4 个 pytest 时间戳改动未记入变更日志、Trace 内 `trace_path: null` |
| 游戏成品观感与体验 | 10 | **6.5** | 16:9 宋代水墨原型实机可玩；**扣 3.5 分**：`HUMAN_PLAYTESTED = NOT_VERIFIED`（0 真人盲测），程序化纹理与商业美术存在明显差距 |
| 展示与简历可验证性 | 5 | **4.0** | 有双 MP4 演示与 6 分钟脚本；**扣 1.0 分**：本地新分支与公开 GitHub `main` 不同步（`398` vs `387`），`JOB_REQUIREMENT_2026_MATRIX.md` 缺一手链接 |
| **独立红队总分** | **100** | **`85.5 / 100`** | **扎实的高质量应届工程作品集，修复 RT-01..RT-06 并同步主干后可稳步进入 90+ 区间** |

### 6.2 `RESUME_FINAL.pdf` 独立红队评分：**`88.0 / 100`**

| 评价维度 | 权重 | 独立红队得分 | 扣分依据 |
| :--- | :---: | :---: | :--- |
| 求职定位清晰度 | 15 | **14.0** | 1 页 A4 目标明确，个人简介精炼 |
| 项目证据真实性 | 20 | **16.5** | 大多数指标真实有据；**扣 3.5 分**：`398` 测试与统一闭环尚未合入公开 GitHub `main`；“UE 5.9 SHA-256 加载校验”“一键回滚”“UNKNOWN 态幂等对账”在当前代码状态（含 RT-01/02/04）下表述偏强 |
| 技术表达深度 | 20 | **18.0** | 架构叙事有深度、能击中 Agent 工程与游戏工具链痛点 |
| 数据口径一致性 | 15 | **13.0** | 多数与真相源一致；**扣 2.0 分**：与公开仓库 `main`（387 tests）存在版本差 |
| 版面与信息密度 | 15 | **14.0** | 1 页 A4、`9.5pt`、证件照规范、无溢出 |
| 面试抗追问能力 | 15 | **12.5** | 若面试官当场深挖 `request_gate` 重入、调用前预算检查或打开 GitHub 核对 `398` 测试，当前状态会被打穿 |
| **独立红队总分** | **100** | **`88.0 / 100`** | **版面与框架优秀，须先修复 P0/P1 代码缺陷、降级 3 处过强措辞并同步推送至 GitHub `main`** |
