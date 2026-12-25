# PHASE1_5_INTERVIEW_READINESS — Phase 1.5 加固后的工程成熟度与面试防线升级

> **对比视角**：复核独立审计时（`PHASE1_INTERVIEW_READINESS.md`）打出的 9 维评分，严格基于 Phase 1.5 新增实证重新定级，绝不把 `MOCK_ONLY` 或单进程 SQLite 夸大为生产级分布式系统。

---

## 一、9 维度工程成熟度前后对照（0–5 分制）

| 维度 | Phase 1 审计分 | Phase 1.5 加固分 | 提分硬核证据 | 仍须诚实承认的剩余边界 |
|---|---:|---:|---|---|
| **Architecture** | 3.5 | **4.0 / 5** | `CopilotOrchestrator` 收口任务状态唯一所有权；新增唯一规范化模块 `canonical.py`；支持多中断点审批与工作流动态 `execution_mode`。 | `orchestrator.py` 仍有内置演示图，Phase 2 接入新业务流时应按模块拆出 `workflows/`。 |
| **Correctness** | 2.5 | **4.0 / 5** | 全部任务/审批状态迁移落盘 SQL CAS（`rowcount==1`）；任务/审批/工具三层同键异参均返 `409`；`list_approvals` 全 SQL 过滤分页；终态 `pending_approval_id` 恒为 `None`。 | 仅在 SQLite 单进程验证，PostgreSQL 多 Worker 属 `NOT_RUN`。 |
| **Security** | 2.0 | **3.8 / 5** | P0-1 生产后门 100% 清除；P1-1 跨用户隔离落到 HTTP+Service 双层；P1-2 哈希唯一口径；P1-3/P1-4 拦截 161 字符头与 4 类别名脱敏绕过；P2-3 防 Windows/UNC 穿越。 | 仍为开发态本地种子账号 + HS256 JWT，非企业级多租户 OIDC/IAM。 |
| **Reliability** | 2.5 | **3.8 / 5** | `TX-Reserve` 原子绑定审批消费与 `STARTED` 占位（回滚实测零耗审批）；C-1..C-7 并发实测并真实捕获修复 `MissingGreenlet` 异步回滚 Bug (`bfd1b38`)；双 OS 子进程真重启恢复 + `UNKNOWN_OUTCOME` ADMIN 对账闭环。 | 缺后台定时僵死 `RUNNING` 扫描器；真断电级 `kill -9` 与 PG 多 Worker 均属 `NOT_RUN`。 |
| **Observability** | 3.0 | **4.0 / 5** | 全链路 `X-Request-ID` 白名单校验（含 500 兜底）；25 类敏感键+URL/DSN/PEM 脱敏且零误伤业务词；`list_tasks` 消除 N+1。 | 尚未接入 Prometheus 指标与 OpenTelemetry 分布式追踪（本地单机阶段暂不强引）。 |
| **Testability** | 3.0 | **4.2 / 5** | 205/205 全绿；14 项独立对抗探针全部永久入库；7 项并发用例查 DB 终态；含独立双子进程重启与可重复迁移脚本实测。 | Live `:8080` (`PID 14984`) `NOT_VERIFIED`；UE 5.9 PIE `NOT_RUN`。 |
| **Maintainability** | 3.0 | **3.8 / 5** | 13 个原子小步提交；单一哈希入口、单一状态迁移入口；全部 Phase 1.5 文档与迁移脚本入库可追溯。 | `orchestrator.py` 与 `tools.py` 体量偏大，Phase 2 扩展前建议按领域拆文件。 |
| **Extensibility** | 3.5 | **4.2 / 5** | 多中断点审批、`execution_mode` 动态声明、统一 `canonical.py`、`TX-Reserve` 底座已可直接承载 Phase 2 Game Design Agent 真实工具。 | `ProposalProvider` 签名需在 Phase 2 泛化以接入结构化 LLM 输出。 |
| **Demonstrability** | 3.0 | **3.5 / 5** | 治理底座与并发/防篡改/重启演示已无明显软肋。 | 仍处于 **`MOCK_ONLY`**（未接真实游戏策划与 UE5 实体链路），Phase 2 完成后将形成完整求职王牌。 |

---

## 二、面试新增王牌实战故事（基于真实 Commit `bfd1b38`）

在面试被追问“你做并发测试真抓到过什么坑吗？”时，现可拿出一手真实工程故事：
- **场景**：在 Phase 1.5 编写 C-5（`approve` 与 `reject_approval` 协程并发竞争同一审批单）回归测试时，代码本已写了 SQL CAS (`WHERE status='PENDING' AND version=:v`)，但压测时依然爆发了 `sqlalchemy.exc.MissingGreenlet` 500 异常。
- **根因定位**：SQL CAS 失败返回 `rowcount == 0` 后调用了 `await session.rollback()`，SQLAlchemy 回滚立即将 ORM 对象 `rec` 置为 expired；下一行构造 `ApprovalValidationError(..., task_id=rec.task_id)` 试图读取过期属性，在异步 session 下触发同步隐式 lazy-load 导致崩溃。
- **根因修复（`bfd1b38`）**：在进入事务分支前显式缓存标量 `rec_task_id = rec.task_id`（并同步排查了 `tools.py:reconcile_unknown_outcome` 同类隐患），修复后 C-5 稳定互斥返回 `409 APPROVAL_CAS_CONFLICT` 且 DB 终态 100% 一致。

---

## 三、仍须恪守的简历红线（Phase 2 完成前绝不越界）

- ✅ **现在可以自信写入简历**：可控任务编排底座、LangGraph `interrupt()` 跨子进程断点续传、`TX-Reserve`/`TX-Complete` 事务分离与 `UNKNOWN_OUTCOME` 人工对账、SQL CAS 并发防重放、统一 Canonicalization 载荷防篡改、205 项含并发与崩溃恢复的自动化回归体系。
- ❌ **当前仍然不能写入简历**：真实 LLM 自主策划决策、真实 UE5.9 自动化资产写入、PostgreSQL 多 Worker 分布式高可用、企业级多租户 IAM。
