# 简历证据逐条核验与修订建议（RESUME_EVIDENCE_UPDATE）

- **只读审查目标**：`D:\Workspace\Resume_v3_95plus_Package\RESUME_FINAL.md`（严格只读，**零修改** `D:\Workspace\Resume_*` 下任何正式文件）
- **原则**：严格区分「代码实现」「自动化离线测试」「Mock/Fake 测试」「真实进程验证」「真实用户验证」，杜绝夸大或口径混算。

---

## 一、核心技术声明逐条对照表

| 简历表述 / 待核验能力 | 当前代码证据 | 测试证据 | 真实运行证据 | 允许使用的表述 | 降级或删除建议 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **SQLite 状态机与 UNKNOWN 崩溃对账（RT-01 / RT-08）** | `apps/forge_harness/state_store.py`（WAL + `BEGIN IMMEDIATE` 7 表）、`unified_balance_loop.py`（`commit_publish_intent` + `loop.reconcile()`） | `P1-01..P1-23`（23/23 通过，含 Windows `spawn` 双进程并发与 7 点故障注入） | 离线 CPython + 真实多进程 SQLite 实测；0 真实外部网络服务 | “基于 SQLite WAL 单一权威状态机实现 `UNKNOWN_PENDING_RECONCILIATION` 防覆写与发布后物理证据对账（23 项故障注入与双进程并发测试通过）” | 勿称“跨 SQLite 与文件系统的分布式原子事务”，需说明通过意图持久化与对账收敛 |
| **Phase 2 双桶预算预留与 `BILLING_UNKNOWN_HELD`（RT-03）** | `state_store.py`（`budget_ledgers` / `budget_reservations`）、`model_router.py`、`unified_balance_loop.py` | `P2-01..P2-14`（14/14 通过，含双进程全局桶竞争与 `os._exit(99)` 孤儿冻结） | 离线模拟 Provider + 真实多进程 SQLite 实测；**真实付费云端计费本轮 `NOT_RUN`** | “落地调用前 Task+Global 双桶原子预算预留与 `BILLING_UNKNOWN_HELD` 保守冻结（离线模拟与多进程崩溃测试 14/14 通过）” | **严禁**写“真实云端 LLM 扣费已实测验证”；需诚实标注外部供应商已产生费用不可逆 |
| **HITL 并发原子迁移（C-02）与发布回滚三表一致（C-04）** | `state_store.py`（`transition_hitl_gate_atomic`、`commit_rollback_intent`、`commit_rollback_completed`）、`hitl_gates.py` | `P3-01`, `P3-02`（通过） | 离线多线程/故障注入实测 | “HITL 三道硬门禁走 SQLite 单事务条件原子迁移消除 TOCTOU；发布校验失败支持回滚意图持久化、三表同步更新与崩溃对账” | 无 |
| **Windows 三态进程探测与所有权文件锁（RT-05）** | `state_store.py`（`conservative_probe_process` + `GetProcessTimes`）、`isolation.py`（`FileLockGuard` v2 + `.recover.lock`） | `P4-01..P4-05`（5/5 通过，含真实 `spawn` 子进程 `os._exit(99)` 与 3 进程竞争恢复） | Windows 11 真实进程实测 | “实现 Windows 三态进程探测（不误判 `ACCESS_DENIED`、识别 PID 重用）与 `lock_id` 所有权校验文件锁及串行化陈旧锁恢复” | 需注明 POSIX 平台未取创建时间，以保守 `UNKNOWN` 兜底 |
| **Read-before-Write 受控写入守卫（RT-06）** | `isolation.py`（`ControlledWriteGuard`、`PathBoundaryError`、`BaselineDriftError`） | `P5-01..P5-04`（4/4 通过，含 `..` 穿越、NTFS Junction 逃逸、基线漂移拦截） | Windows 11 真实 NTFS Junction 实测 | “实现应用级 `ControlledWriteGuard` 拦截路径穿越、符号链接/NTFS Junction 逃逸与受保护基线哈希漂移” | **严禁**夸大为“OS 级沙盒”；须说明统一闭环使用沙盒目录 + WriteGuard，非运行时 Worktree |
| **UE5 集成与六层验证（RT-02）** | `unified_balance_loop.py`（`ue5_verification_layers` A–F）、`scripts/verify_ue5_release_runtime.py`、`runtime_release_adapter.py` | `P6-01..P6-05`（通过） | **Layer C 真实 `UnrealEditor-Cmd.exe`（UE 5.9.0, PID `6432`）加载临时候选 Release `PASS`**；Layer D/E/F 本轮 `NOT_RUN` | “实现纯 stdlib Release 适配器并通过真实 UE 5.9 无头进程（`UnrealEditor-Cmd.exe`）Layer C 候选快照加载校验（正式 Release 零改动）” | **删改原简历**“纯 stdlib UE 5.9 SHA-256 加载校验”这类易被误解为完整 UE5 Runtime 的笼统表述，明确写到 Layer C |
| **Paired CRN 多策略评测与退化门禁（RT-07）** | `unified_balance_loop.py`（`run_multi_policy_crn_eval` + `evaluate_crn_regression_gate`）复用 `phase14_eight_bot_benchmark.py` | `P7-01..P7-06`（通过）+ 160 局 8 策略 `full_crn` + 48 局负向控制阻断 | 真实 10 层 `RiftTableRuntime` 离线仿真 | “复用真实 10 层游戏运行时 8 策略 Paired CRN 评测并落地 `CRN_REGRESSION_BLOCKED` 退化门禁（破坏性负向控制 0 审批 0 发布阻断）” | 原简历“共享内核 Paired CRN”建议更新为“复用真实 8 策略 10 层运行时 Paired CRN 退化门禁” |
| **全仓自动化测试数量** | `tests/` 全仓 | 以本轮 `artifacts/logs/phase8_full_repo_pytest.log` 真实统计为准（见 `TEST_COVERAGE_REPORT.md`） | 本地 Windows 11 / Python 3.12 实跑 | 合并至 `main` 后更新为真实全仓通过数 | **当前禁止**在未合并前把本分支新增测试数写入对外正式简历；原简历 `398` 需在合并后按实测日志同步 |
| **真实云端 LLM 评测（历史 GameBench）** | `scripts/eval_pass_k_stability.py`、`artifacts/phase_d7/gamebench_v1_report.md` | 历史 24 次真实 `qwen3.7-plus` 调用记录 | 历史证据保留；本轮可靠性收尾未重跑（`NOT_RUN`） | 保留“历史实测 `qwen3.7-plus` 24 次真实调用 `pass^3 = 75.0%`、0/24 非法逃逸” | 严禁把本轮离线可靠性测试包装成新的真实云端调用 |
| **GUI PIE 性能采样 / Packaged Build / 真人试玩** | 历史 `artifacts/phase_d5/ui_audit_report.json`、`scripts/package_win64_demo.ps1`、`docs/playtest/` | 本轮均未重跑 | 历史短时采样 `1600×903` 59.57 FPS；本轮 E/F = `NOT_RUN`；真人试玩 = `NOT_VERIFIED` | 保留“历史短时采样 59.57 FPS”并明确标注边界 | 严禁宣称已完成 Packaged Build 或外部真人试玩 |
