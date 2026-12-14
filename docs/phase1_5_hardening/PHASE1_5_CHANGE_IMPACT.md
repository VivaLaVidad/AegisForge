# PHASE1_5_CHANGE_IMPACT — 文件变更清单、API 兼容性、测试迁移与进程处置影响分析

---

## 一、文件级变更清单与保护边界核验

### 1.1 绝对受保护路径（Phase 1.5 严格保持 `0 行差异`）
- `apps/liaozhai_combat_kernel/` — **不修改**
- `ue5_rift_echoes/` — **不修改**
- `apps/forge_backend/agents/config_gen_graph.py` — **不修改**
- 游戏战斗公式、卡牌数值、UE5 玩法逻辑、正式 AIGC 资产 — **不修改**
- `docs/phase1_independent_audit/`（9 份独立审计报告）— **不删除、不覆盖、不修改**
- `data/aegisforge_dev.db` — **不清理、不擅自改写**

### 1.2 计划新增文件（Stage B 获批后）
| 文件路径 | 职责 |
|---|---|
| `apps/forge_backend/copilot/canonical.py` | 唯一 Payload 规范化与带命名空间/版本 SHA-256 哈希模块（`P1-2`） |
| `scripts/migrate_phase1_5_copilot.py` | 可重复执行的 `copilot_task_runs.request_hash` 数据库迁移与校验脚本（`P0-2`） |
| `tests/test_phase1_5_canonical_and_redaction.py` | 规范化、脱敏、Request ID、Windows 路径穿越单测 |
| `tests/test_phase1_5_security_hardening.py` | 无后门、所有权隔离、终态审批一致性、SQL 分页、多中断点回归测试 |
| `tests/test_phase1_5_transactions_and_concurrency.py` | 幂等冲突、单事务原子占位、SQL CAS、7 项并发竞态测试 |
| `tests/test_phase1_5_crash_and_recovery.py` | 6 类崩溃与恢复窗口测试（含独立临时子进程重启） |
| `docs/phase1_5_hardening/PHASE1_5_*.md`（9 份交付报告） | Stage B 验收交付文档（与 Stage A 4 份规划文档共存，不覆盖） |

### 1.3 计划修改文件（Stage B 获批后）
| 文件路径 | 涉及缺陷 | 核心改动摘要 |
|---|---|---|
| `apps/forge_backend/models/entities.py` | `P0-2` | `CopilotTaskRun` 增加可空 `request_hash: Mapped[str \| None]`（`String(64)`） |
| `apps/forge_backend/copilot/state_machine.py` | `P0-2`, `P0-4`, `P1-1` | 新增 `IdempotencyConflictError(409)`、`ToolExecutionInProgressError(409)`、`TaskCASConflictError(409)`、`TaskOwnershipError(403)` |
| `apps/forge_backend/copilot/trace.py` | `P1-2`, `P1-3`, `P1-4`, `P2-2` | 委托 `canonical.py`；新增 `validate_or_generate_request_id`；升级键归一化+值正则脱敏器；`export_task_trace` 补全 `tenant_id` 与所有权检查及 `authorization_reason` 脱敏 |
| `apps/forge_backend/copilot/policy.py` | `P0-1`, `P1-1`, `P0-3` | 注入 `git_branch_provider` 移除 `ctx.get("git_branch")`；新增 `authorize_in_session` 与任务/审批主体访问控制函数 |
| `apps/forge_backend/copilot/approvals.py` | `P0-2`, `P0-3`, `P0-4`, `P1-2`, `P1-6` | 移除 `reject()` 内直接改写 `CopilotTaskRun`；新增 `*_in_session` 方法供单事务复用；建单前走统一规范化哈希；`list_approvals` 改为同事务批量过期 + SQL 过滤分页 |
| `apps/forge_backend/copilot/tools.py` | `P0-1`, `P0-2`, `P0-3`, `P1-2`, `P1-4`, `P2-2`, `P2-3` | 删除 `simulate_failure`；单事务 `TX-Reserve` 合并审批消费+`STARTED` 占位+精准 `IntegrityError` 捕获；`TX-Complete` SQL CAS；陈旧 `STARTED` 升级与人工对账；Windows/UNC 路径穿越防护；补 `tenant_id` 与 `authorization_reason` 脱敏 |
| `apps/forge_backend/copilot/orchestrator.py` | `P0-1`, `P0-2`, `P0-4`, `P1-1`, `P1-5`, `P2-1` | 删除全部测试后门与 `input_payload` 严格 Schema 校验；单一所有权 SQL CAS `transition_task_in_session`；单事务 `cancel_task` 与 `reject_approval`；`resume_task` 预检权限/过期/多中断点；`get_pending_approval_id` 终态返 `None` 与批量映射；工作流动态 `execution_mode` |
| `apps/forge_backend/api/copilot_routes.py` | `P0-1`, `P0-4`, `P1-1`, `P1-4`, `P1-5`, `P1-6` | 删除 `execution_payload_override`；`reject` 经 Orchestrator 单事务执行；错误响应 `exc.message` 脱敏；`list_tasks` 消除 N+1；透传主体 `user` 到全部查询/审批列表做权限隔离 |
| `apps/forge_backend/main.py` | `P1-3` | `attach_request_id` 中间件改用 `validate_or_generate_request_id`；确保未捕获异常响应也带合法 `X-Request-ID` |
| `tests/test_phase1_copilot_*.py`（3 个既有 Phase 1 测试文件） | `P0-1`, `P1-1`, `P2-2` | 见下文第三节，仅迁移后门调用与假 `tenant_id`，不放宽断言 |

---

## 二、API 兼容性影响矩阵

### 2.1 原有 38 条非 Copilot API
- **路径与 HTTP 方法**：0 变更。
- **请求/响应 JSON 结构与鉴权逻辑**：0 变更。
- **唯一横切影响（`X-Request-ID` 中间件）**：
  - 合法头（匹配 `^[A-Za-z0-9._-]{1,64}$`）：100% 原样透传；
  - 缺失或非法头（超长/含控制字符）：由服务端自动生成 `req_<16hex>`，**不会因旧客户端未传或传异常头导致 400 崩溃**，保持 100% 向后兼容。

### 2.2 Copilot 10 条 API 的安全加固行为变化（均为有意缺陷修复）

| 接口 | 变更前（缺陷行为） | 变更后（加固行为） | 归属缺陷 |
|---|---|---|---|
| `POST /api/v1/copilot/tasks` | 接受 `git_branch_override` / `simulate_*` | 严格 Schema 拒绝并返回 **`422`** | `P0-1` |
| `POST /api/v1/copilot/tasks` | 同 `idempotency_key` 异参静默返回 `200` | 返回 **`409 IDEMPOTENCY_KEY_CONFLICT`** | `P0-2` |
| `POST /api/v1/copilot/tasks` | `readonly_status_check` 返回 `execution_mode="mock"` | 诚实返回 `execution_mode="real_readonly"` | `P2-1` |
| `POST /api/v1/copilot/tasks/{id}/resume` | 接受 `execution_payload_override` | 字段彻底移除，提交即返 **`422`** | `P0-1` |
| `POST /api/v1/copilot/tasks/{id}/resume` | 非授权角色调用先把任务切 `RUNNING` 再失败；已 `APPROVED` 后过期返 200 `FAILED` | 前置拦截返 **`403`**（任务保持原态）；过期统一返 **`409 APPROVAL_EXPIRED`** | `P1-1`, `P2-1` |
| `POST /api/v1/copilot/tasks/{id}/cancel` | 同租户任意 `QA` 可取消他人任务 (`200`) | 非创建者且非 `ADMIN` 一律返 **`403 TASK_OWNERSHIP_REQUIRED`** | `P1-1` |
| `GET /api/v1/copilot/tasks/{id}` & `/trace` | 同租户 `VIEWER`/`QA` 可读任意他人任务与 Trace | 非创建者、非 `ADMIN`、非审批上下文 `LEAD_DESIGNER` 一律返 **`403 TASK_ACCESS_DENIED`** | `P1-1` |
| `GET /api/v1/copilot/tasks` & 单任务响应 | `SUCCEEDED`/`CANCELLED` 任务仍返 `pending_approval_id` | 仅 `WAITING_APPROVAL` 返回有效 `PENDING` ID，其余状态恒返 `null` | `P1-5` |
| `GET /api/v1/copilot/approvals` | 先分页后内存过滤，可能漏数据；无非审批角色所有权过滤 | SQL 层过期同步 + 主体范围过滤 + 状态过滤后再分页 | `P1-6`, `P1-1` |
| `POST /api/v1/copilot/approvals/{id}/reject` | 独立锁双写，竞态可覆盖任务状态 | 单事务 SQL CAS 联锁，竞态返 **`409`** | `P0-4` |

---

## 三、既有 3 个 Phase 1 测试文件的精准迁移清单（绝不放宽断言）

| 文件与精确行号 | 既有测试存在的问题 | Stage B 迁移方式 |
|---|---|---|
| `tests/test_phase1_copilot_lifecycle.py:86` | 断言 `readonly_status_check` 的 `execution_mode == "mock"` | 更新为断言 `"real_readonly"`（更准确反映真实代码行为，`P2-1`） |
| `tests/test_phase1_copilot_lifecycle.py:106-111` | 断言 `viewer_demo` 可直接读 `qa_demo` 创建的任务（`200`） | 收紧为断言 `viewer_demo` 跨用户读返 `403`，同时增加 `qa_demo` 读本人任务与 `admin_demo` 读全租户任务均返 `200`（`P1-1`） |
| `tests/test_phase1_copilot_lifecycle.py:132, 148` | 通过公开 API 传 `simulate_error: True` 和 `simulate_sleep_sec: 2.2` 测试失败与超时 | 改为在测试中通过 `monkeypatch` 替换 `project.read_status` 工具处理器注入异常/延时，彻底脱离生产后门（`P0-1`） |
| `tests/test_phase1_copilot_policy_and_approval.py:65-66` | 构造 `viewer`/`admin` 测试用户时硬编码假 `tenant_id="t1"` | 改为从测试 DB 查询真实 `copper_studio` 的 `tenant_id`（`P2-2`） |
| `tests/test_phase1_copilot_policy_and_approval.py:87, 121, 140` | 通过 `git_branch_override` 测 L3 保护分支拒绝与特性分支放行 | 改为在测试中注入 `app.state.copilot_policy._git_branch_provider = lambda _: "main"` 与 `"feat/phase1.5-hardening"`（`P0-1`） |
| `tests/test_phase1_copilot_policy_and_approval.py:266` | 通过公开 `/resume` 传 `execution_payload_override` 测审批篡改拦截 | 改为在 Service/DB 层模拟审批后参数漂移或直接向 `tools.invoke` 传篡改载荷测试 `APPROVAL_PAYLOAD_MISMATCH`，同时断言公开 `/resume` 传该字段直接返 `422`（`P0-1`） |
| `tests/test_phase1_copilot_persistence_and_trace.py:151, 180` | 通过 `simulate_l4_failure: "unknown_outcome"` 触发未知结果，并在 L180 误将 `tenant_id` 填成 `task_id` | 改为测试内 `monkeypatch` L4 mock handler 抛出 `UnknownSideEffectError`，并将 L180 修正为真实 `tenant_id`（`P0-1`, `P2-2`） |

---

## 四、常驻 `:8080` 服务进程记录与审批请求

### 4.1 当前进程实测档案（Stage A 未做任何干预）
- **PID**：`14984`
- **监听地址**：`127.0.0.1:8080`
- **启动时间**：`2026-12-14 03:06:23`
- **命令行**：`"D:\Python1\python.exe" -m uvicorn apps.forge_backend.main:app --host 127.0.0.1 --port 8080`
- **代码版本状态**：早于 Phase 1 路由上线（`/openapi.json` 仅 38 条路由，`COPILOT_ROUTES=0`），与当前仓库代码漂移。
- **潜在影响**：直接杀掉可能中断用户当前本地调试会话或浏览器中打开的 `/studio` 页面。

### 4.2 请求用户明确决策（与 Stage B 审批一并确认）
1. **核心决策**：是否批准上述 Stage A 修复方案（含 `CopilotTaskRun.request_hash` 可空列迁移脚本、全部 4 P0 + 6 P1 + P2-1/P2-2/P2-3 修复及 12 步小提交顺序），授权创建 `feat/phase1.5-hardening` 分支进入 Stage B 编码？
2. **可选进程决策**：在 Stage B 全部测试通过后，是否授权重启本机 `:8080` 进程（终止旧 `PID 14984` 并以新代码拉起 `127.0.0.1:8080`）以完成 Live `:8080` 38+10 路由联合验证？若暂不批准，Stage B 将保持 `PID 14984` 不动，仅在独立临时端口（如 `127.0.0.1:18080`）完成隔离实机验证，并如实保留 Live `:8080` 为 `NOT_VERIFIED`。
