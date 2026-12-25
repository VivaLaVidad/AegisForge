# PHASE1_SECURITY_AUDIT — 身份认证、L0–L4 权限、审批防篡改与工具安全审计

> **权限模型定性**：当前实现为**本地开发态单机应用层权限治理模型**（4 个硬编码种子账户 + 本地 HS256 JWT Secret），**绝非生产级企业多租户 RBAC/IAM 系统**。

---

## 一、权限校验执行位置核查

| 层级 | 执行机制 | 实证结论 |
|---|---|---|
| **API 接口层** (`copilot_routes.py`) | `Depends(get_current_user)` / `require_roles(...)` | 覆盖全部 10 个 `/api/v1/copilot/*` 路由，无未鉴权接口；但 `/cancel`、`/resume` 缺用户归属校验（`P1-1`）。 |
| **Orchestrator 层** (`orchestrator.py`) | 在恢复前检查任务与审批状态 | **缺陷**：`resume_task`（L763）先切 `RUNNING` 再调图内工具鉴权，导致无权用户也能毒杀他人任务（`P1-1`）。 |
| **ToolRegistry + PolicyEngine 层** (`tools.py`, `policy.py`) | 白名单 → Pydantic 校验 → `PolicyEngine.authorize` → 拒权落盘 `DENIED` | **对抗实测 ADV-10 PASS**：绕过 API 直接调用 `tools.invoke` 仍被 `PolicyEngine` 拦截并落盘审计。 |

---

## 二、高危安全缺陷逐项审计（含对抗实测证据）

### 1. [P0-1] 生产 API 暴露测试后门：`git_branch_override` 绕过 L3 门禁、`execution_payload_override` 暴露于 `/resume`
- **代码位置**：`orchestrator.py:179-181`、`policy.py:102-112`、`copilot_routes.py:32-36`、`orchestrator.py:141-145, 287-289, 345-347`。
- **实际漏洞**：
  1. `step_apply_l3` 将用户输入 `input_payload["git_branch_override"]` 透传给 `policy_context["git_branch"]`，而 `PolicyEngine` 优先信任 `ctx.get("git_branch")`，**允许调用方在仓库处于 `main`/`master` 时传入 `"feat/fake"` 100% 绕过 L3 分支保护**！
  2. `CopilotTaskResumeRequest` 在公开生产接口暴露 `execution_payload_override`，任何同租户 `QA_ENGINEER` 以上用户均可借此触发篡改失败并将他人已审批任务永久置为终态 `FAILED`。
  3. `input_payload` 允许注入 `simulate_sleep_sec` / `simulate_error` / `simulate_l4_failure`，构成测试桩泄漏至生产面。

### 2. [P1-1] 同租户跨用户越权（IDOR / 横向越权破坏）
- **对抗实测 ADV-9（FAIL）**：
  - `viewer_demo` 读取 `designer_demo` 的完整 Trace → HTTP **`200`**（同租户只读全可见，无任务归属隔离）。
  - **`qa_demo` 直接调用 `POST /api/v1/copilot/tasks/{designer_task_id}/cancel` → HTTP `200`**，成功取消了 `designer_demo` 发起的任务！
- **根因**：`copilot_routes.py:228-261` 只检查 `tenant_id` 相同且角色 ∈ `{QA, LEAD_DESIGNER, ADMIN}`，完全未核验 `task.created_by == user.username`（更佳应绑定不可变 `user_id`）。

### 3. [P1-2] L4 审批 `payload_hash` 规范化不一致漏洞
- **代码位置**：`approvals.py:71, 364` vs `tools.py:384-385, 412` vs `trace.py:43-46`。
- **L4 审批 10 项核查表**：
  1. 参数篡改后立即失效：**PASS**（ADV-4 篡改 `dry_run_only: True -> False` 返回 `APPROVAL_PAYLOAD_MISMATCH`）。
  2. 审批单跨任务复用：被 `rec.task_id != task_id` 阻断（**PASS**）。
  3. 审批单跨工具复用：被 `rec.requested_action != tool_name` 阻断（**PASS**）。
  4. 审批单跨用户/执行人限制：**未绑定指定执行人**（任何同租户 `LEAD_DESIGNER`/`ADMIN` 均可持审批单恢复）。
  5. 重复消费与 10 协程并发消费：**PASS（单进程）**（ADV-1 实测 `1 consumed / 9 denied`；多 Worker 见可靠性报告）。
  6. 审批过期与执行竞态：在写锁+事务内核验 `now >= exp`，单进程受保护。
  7. 审批人禁止自审：**PASS**（`SELF_APPROVAL_FORBIDDEN`；但比对 `username` 而非不可变 `user_id`）。
  8. 已拒/已过期/已取消审批恢复：**PASS**（均被拦截）。
  9. 重启后重放已消费审批：**PASS**（幂等或 `APPROVAL_ALREADY_CONSUMED`）。
  10. **规范化算法缺陷（FAIL）**：`create_or_get_approval` 对原始 `dict` 哈希，而 `tools.invoke` 先经 Pydantic `model_validate` 再 `model_dump(mode="json", exclude_none=True)` 后哈希；且 `json.dumps` 未设 `allow_nan=False`、未统一 `1` vs `1.0` 与 Pydantic 默认值补全。若提案含 `None` 值或省略带默认值字段，合法未篡改审批将被误杀。

### 4. [P1-3] `X-Request-ID` 头部与日志注入面
- **对抗实测 ADV-11（FAIL）**：发送 161 字符超长 `X-Request-ID` 原样回显（`req_id_echoed_len: 161`）并写入定义为 `String(64)` 的 DB 列。无正则与长度校验，PostgreSQL 下直接 500 截断崩溃，且存在日志注入风险。

### 5. [P1-5] 敏感信息脱敏绕过与漏脱敏点
- **对抗实测 ADV-11（FAIL）**：输入嵌套对象 `{"X-API-KEY": "secret1", "JWT": "raw_jwt_val", "auth": "raw_auth_val", "pwd": "raw_pwd_val", "note": "Bearer my_tok_123"}`，导出 Trace JSON 实测结果：
  - `x_api_key_leaked: true`（连字符 `-` 绕过 `api_key` 子串匹配）
  - `jwt_alias_leaked: true`
  - `auth_alias_leaked: true`
  - `pwd_alias_leaked: true`
  - `bearer_pattern_leaked: false`（唯一被正则拦住项）
- **漏调点**：`tools.py:450` 与 `trace.py:215` 的 `authorization_reason` 以及 `copilot_routes.py:157` 错误响应的 `exc.message` 均未过 `redact_string`。

### 6. [P2-3] L3 路径穿越在 Windows 平台的反斜杠缺口
- `tools.py:153` 仅检查 `".." in target or target.startswith("/") or ":" in target`，在 Windows 下未拒绝 `\` 或 UNC 路径 `\\server\share`。当前虽为 `MOCK_ONLY`，接入真实文件写前必须改为 `Path.resolve().is_relative_to(sandbox_root)`。
