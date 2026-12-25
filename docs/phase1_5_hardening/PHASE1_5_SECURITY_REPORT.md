# PHASE1_5_SECURITY_REPORT — Phase 1.5 应用安全与权限治理复核报告

> **安全边界定性**：本系统当前为**经过纵深加固的本地单机应用层权限治理底座**（4 个开发态种子账户 + 本地 HS256 JWT Secret），仍**非**企业级多租户 OIDC/IAM 系统，但在应用层已彻底消除独立审计暴露的全部 P0/P1 安全漏洞。

---

## 一、安全漏洞清零核查表

| 缺陷编号 | 风险描述 | 修复 Commit | 修复位置与机制 | 复测结论 |
|---|---|---|---|---|
| **P0-1** | 生产 API 暴露 `git_branch_override` 绕过 L3、`execution_payload_override` 覆盖已审批载荷、`simulate_*` 泄漏至公开入参 | `6c4e5b9` | `copilot_routes.py:32-35`, `tools.py:77-82`, `policy.py:130-141`, `orchestrator.py:60-115`：彻底删除公开后门字段；建立严格 `TASK_INPUT_SCHEMAS` (`extra="forbid"`) + 递归拒禁词；`PolicyEngine` 仅通过服务端 DI `git_branch_provider` 读取真实分支 | **`PASS`**（所有后门探针返 `422`，`PolicyEngine` 完全忽略调用方 `ctx["git_branch"]`） |
| **P1-1** | 同租户跨用户越权破坏（`qa_demo` 取消 `designer_demo` 任务返回 `200`；低权角色 `/resume` 毒杀他人任务；`viewer` 读他人 Trace） | `9f91b03` | `policy.py:38-100`, `orchestrator.py`, `trace.py`, `approvals.py`, `copilot_routes.py`：HTTP 与 Service 双层执行主体归属矩阵；`cancel_task` 仅限创建者或 `ADMIN`；`resume_task` 在切 `RUNNING` 前先校验角色权限上限与归属 | **`PASS`**（ADV-9 全阻断返 `403`，任务保持 `WAITING_APPROVAL` 未被污染） |
| **P1-2** | 审批创建与工具执行哈希规范化双口径不一致；缺 `allow_nan=False`、NFC、Decimal/datetime 归一化 | `88e320a` | `copilot/canonical.py` + `tools.py:normalize_arguments`：审批建单与工具执行共用同一 Pydantic 校验 + `compute_canonical_hash(scope, name, payload, schema_version)` | **`PASS`**（全仓单一哈希入口，固定测试向量与省略默认值一致，单布尔篡改 ADV-4 拦截） |
| **P1-3** | `X-Request-ID` 无长度与字符集校验，161 字符原样回显入库构成日志注入与 PG 截断风险 | `8685009` | `trace.py:validate_or_generate_request_id` + `main.py:attach_request_id`：强制 `^[A-Za-z0-9._-]{1,64}$`，非法/超长/含 `\r\n` 替换安全服务端 ID，500 兜底响应同样附带有效 `X-Request-ID` | **`PASS`**（ADV-11 161 字符与 `\r\n` 注入全拦截） |
| **P1-4** (审计 P1-5) | `X-API-KEY`/`JWT`/`auth`/`pwd` 等别名与连字符绕过脱敏；`authorization_reason` 与错误 `message` 漏脱敏 | `f215c8c` | `trace.py:is_sensitive_key` + `redact_string` + `copilot_routes.py:124,146,157` + `tools.py`：拆词+紧凑归一化匹配 25 类凭据键，正则覆盖 Bearer/Basic/sk-/JWT/URL 凭据/Query/PEM，零误伤 `author`/`token_usage` | **`PASS`**（ADV-11 全部敏感值 0 泄漏，业务字段 0 误伤） |
| **P2-2** | `tools.py` 与 `trace.py` 个别查询未显式附加 `tenant_id` 条件 | `a854380`, `9f91b03` | 全部 `CopilotToolCall`、`CopilotApprovalRecord`、`CopilotTaskRun` 查询均强制显式带 `tenant_id == tenant_id` | **`PASS`** |
| **P2-3** | L3 路径校验未拦截 Windows 反斜杠 `\` 与 UNC 路径 `\\host\share` | `56a3f5a` | `tools.py:_apply_isolated_mock_patch`：显式拒绝 `\`、`\x00`、`:`、前导 `/`、`..` 并校验 `(repo_root / target).resolve().is_relative_to(repo_root.resolve())` | **`PASS`**（7 种 POSIX/Windows/UNC 穿越路径全拒绝） |

---

## 二、安全防御深度核查（OWASP Agentic Top 10 2026 对照）

- **工具白名单与非 API 绕过防护**：ADV-10 复测证实绕过 HTTP 直接调 `CopilotToolRegistry.invoke` 仍被 `PolicyEngine` 阻断并落盘 `DENIED` 审计记录。
- **审批防篡改与不可重放**：审批绑定 `(tenant_id, task_id, tool_name, schema_version, canonical_payload_hash)`，在单事务 `TX-Reserve` 中通过 SQL CAS 一次性消费；幂等冲突或 TX 回滚时审批**零消耗**。
- **人工对账最小权限**：`reconcile_unknown_outcome` 严格限定 `Role.ADMIN`，非管理员调用返回 `403 RECONCILIATION_FORBIDDEN`。

---

## 三、残留安全边界与诚实限制

1. 身份认证仍为开发态固定种子账号 + 本地 HS256 JWT，生产上线前须对接企业级 OIDC/SSO 与密钥轮换。
2. 所有写工具目前均为 **`MOCK_ONLY`**；Phase 2 接入真实文件写入或 UE5 数据导出时，必须继续通过独立的沙箱根目录、白名单格式校验与 L4 审批门禁，绝不赋予 Agent 任意 Shell/Python/蓝图执行权。
