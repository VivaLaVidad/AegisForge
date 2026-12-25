# Phase 1 已知局限与后续阶段依赖关系（Known Limitations）

> **诚实声明**：Phase 1 仅解决了 `RT-01`（UNKNOWN 状态机防覆盖）与 `RT-08`（发布后崩溃幂等对账）及其必要的 SQLite WAL 状态基础。以下局限**客观存在**，绝不因 Phase 1 专项测试 43/43 通过而宣称整个可靠性整改已完成。

---

## 一、Phase 1 自身边界与诚实局限

1. **跨资源崩溃窗口的本质边界**：SQLite WAL + `BEGIN IMMEDIATE` 仅保证 5 张数据库表内部的 ACID 原子性，**不是 SQLite 与外部文件系统 `sandbox_releases/` 之间的跨资源原子事务**。`publish_release()` 成功落盘与 `commit_publish_success()` 提交之间的崩溃窗口依赖确定性 `release_idempotency_key` 与 `loop.reconcile()` 物理证据核验进行补偿收敛，而非消除该窗口本身。
2. **POSIX 进程创建时间缺失**：Windows 下 `get_process_creation_time(pid)` 通过 `GetProcessTimes` 获取 100ns 创建时间戳可检测 PID 重用；而在非 Windows (POSIX) 平台当前返回 `None`（仅依赖 `os.kill(pid, 0)`，暂无法在 POSIX 探测 PID 重用）。
3. **测试范围限于 Phase 1 专项集（43 项）**：本轮按授权未执行全仓 387/398 项回归测试（避免刷新 Phase 8 待处理的 4 个时间戳文件），因此全仓回归状态需待 Phase 8 复验。
4. **零真实云端 LLM / 零真实 UE5 进程运行**：本轮全部 43 项测试均在离线 CPython 3.12 + `FakeDeterministicBalanceProvider` 下执行。

---

## 二、刻意留待 Phase 2–10 处理的未解决问题与依赖关系

| 后续阶段 | 对应红队项 | 当前状态（Phase 1 结束时） | 与 Phase 1 的依赖关系 |
| :---: | :---: | :--- | :--- |
| **Phase 2** | **RT-03**（预算预留与计费安全） | **未整改**（`unified_balance_loop.py` 仍为调用后调用 `router.authorize_and_record()`，无跨进程原子预算预留表） | 可直接复用 Phase 1 建立的 `SQLiteHarnessStateStore` 增加 `budget_reservations` 表，实现跨进程原子调用前预留与 `BILLING_UNKNOWN_HELD` |
| **Phase 3** | **RT-04**（全量持久化与 Trace/错误分级） | **部分解决**（请求/门禁/发布状态已迁入 SQLite 并修正 `trace_path` 顺序；尚待完善重试策略、JSON 损坏恢复演练与 Trace 完整关联校验） | 直接构建在 `state_store.py` 之上 |
| **Phase 4** | **RT-05**（Windows 文件锁 `isolation.py`） | **未整改**（`isolation.py` 刻意零改动，其 `_is_pid_alive` 与 `release()` 所有权缺陷仍在；Phase 1 租约探测已独立实现保守三态探测未复用它） | 独立于 Phase 1，可直接将 `state_store.py` 中已验证的 Windows `GetLastError() == 5` + `GetProcessTimes` 模式应用到 `isolation.py` |
| **Phase 5** | **RT-06**（RBW 强制写入约束） | **未整改**（`ReadBeforeWriteSnapshot` 仍仅采样 3 个基线文件，未在写入路径强制拦截） | 依赖 Phase 4 锁与写入策略收敛 |
| **Phase 6** | **RT-02**（UE5 六层验证字段重构与独立真机验证） | **未整改**（`BalanceLoopResult.ue5_loader_verified` 仍保留原字段名兼容旧测试，尚未拆为 6 层结构并跑独立 UE5 进程脚本） | 在 Phase 1 物理证据校验基础上扩展 6 层验证矩阵 |
| **Phase 7** | **RT-07**（CRN 评测升级与退化门禁） | **未整改**（`run_paired_crn_kernel_eval` 仍为轻量 2 波，未接入完整 8-Bot Paired CRN 退化阻断） | 依赖 Phase 1 状态机（退化时可转 `TERMINAL_FAILURE`） |
| **Phase 8–10** | 副作用清理、全仓回归、一手招聘矩阵、简历同步与最终门禁 | **未开始**（4 个历史时间戳文件保持原状待 Phase 8 处理；`main` 合并与 GitHub 推送继续保持 **`BLOCKED`**） | 需 Phase 1–7 全部通过后执行 |
