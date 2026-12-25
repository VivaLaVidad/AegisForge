# PHASE1_TEST_QUALITY_AUDIT — 测试质量审查与 12 项独立对抗性验证报告

> **核心结论**：`188 passed` 只能证明“当前代码在理想单线程快乐路径与既有测试假设下通过”，**绝不能证明系统没有并发、权限或幂等漏洞**。独立对抗验证直接打穿 6 项真实缺陷。

---

## 一、既有 Phase 1 测试套件（`tests/test_phase1_copilot_*.py`）质量缺陷审计

| 测试文件与行号 | 发现的测试质量缺陷 | 造成的漏网问题 |
|---|---|---|
| `test_phase1_copilot_persistence_and_trace.py:180` | 构造测试用户时错将 `tenant_id` 填成了 `tr["task"]["task_id"]`（非真实租户 ID），测试依然绿灯！ | 恰恰反向暴露了 `tools.py:345` 查幂等记录**缺失 `tenant_id` 过滤**的真实隔离漏洞。 |
| `test_phase1_copilot_policy_and_approval.py:65-66` | 构造 `viewer`/`admin` 测试用户时硬编码伪造 `tenant_id="t1"`，往 `copper_studio` 的任务里写入 `CopilotToolCall`，而 `export_task_trace` 照常导出。 | 反向暴露了 `trace.py:154` 查询 `CopilotToolCall` **未校验 `tenant_id`**。 |
| `test_phase1_copilot_policy_and_approval.py:121, 266` | 直接依赖生产 API 的 `git_branch_override` 与 `execution_payload_override` 测试后门。 | 将 **[P0-1] 生产后门** 固化进了回归测试，而非通过 DI/monkeypatch 测试。 |
| `test_phase1_copilot_lifecycle.py:179-185` | 取消任务后只断言任务 `CANCELLED` 和审批 `CANCELLED`，未断言 `pending_approval_id is None`。 | 漏检 **[P1-4] 完结/取消任务仍返回 `pending_approval_id`**。 |
| 全部 3 个 Phase 1 测试文件 | 零并发 `asyncio.gather` 竞态测试、零同幂等键不同 payload 冲突测试、零同租户跨用户越权测试、零脱敏别名/异常消息测试、零超长/畸形 `X-Request-ID` 测试、零 `list_approvals` 分页过滤测试。 | 全部 4 个 P0 与 6 个 P1 中的绝大多数均在 188 passed 掩护下漏网。 |

---

## 二、12 项独立对抗性验证原始结果（独立临时目录执行，零改原测试）

| # | 对抗性测试场景 | 执行方式 | 实际观测输出 | 状态 |
|---:|---|---|---|---|
| **ADV-1** | 10 协程并发消费同一 L4 审批 (`verify_and_consume_for_l4`) | 临时脚本 `asyncio.gather` | `consumed: 1, denied: 9` | **PASS** |
| **ADV-2** | 5 协程并发以相同新 `idempotency_key` 调用 `tools.invoke` | 临时脚本 `asyncio.gather` | `1× OK:False`, **`4× ERR:IntegrityError`** | **FAIL** (**P0-2**) |
| **ADV-3** | 工具层：同 `idempotency_key` 配不同参数 (`CARD_EmberSlash` → `CARD_DIFFERENT_CARD`) | 临时脚本 | `SILENTLY_REPLAYED_OLD_RESULT` (`replayed=True`) | **FAIL** (**P0-2**) |
| **ADV-3b** | 任务层：`POST /tasks` 同 `idempotency_key` 配不同 `input_payload` | 临时脚本 HTTP | HTTP `200`, `idempotent_replay=True`（应为 409） | **FAIL** (**P0-2**) |
| **ADV-4** | 审批通过后篡改单个布尔字段 (`dry_run_only: True → False`) | 临时脚本 HTTP | `status: FAILED`, `err: APPROVAL_PAYLOAD_MISMATCH` | **PASS** |
| **ADV-5** | 任务取消后尝试用旧 Checkpoint 恢复 | 既有测试复核 | HTTP `409 INVALID_STATE_TRANSITION` | **PASS** |
| **ADV-6** | 已消费审批后重放 `POST /resume` | 既有测试复核 | HTTP `200 idempotent_replay=True`, 副作用计数 `1` | **PASS** |
| **ADV-7** | 审批过期与执行并发 / 审批后过期 | 静态+既有复核 | `PENDING` 过期拦截 409；`APPROVED` 后过期先转 `RUNNING` 再返 200 `FAILED`（语义不统一） | **PARTIAL / P2-1** |
| **ADV-8** | 两个不同任务共享相同工具参数 | 临时脚本 | 各自独立执行，作用域 `(task_id, idempotency_key)` 隔离 | **PASS** |
| **ADV-9** | 同租户跨用户越权（`viewer` 读 `designer` Trace；`qa` 取消 `designer` 任务） | 临时脚本 HTTP | `viewer` 读 `200`；**`qa_demo` 取消 `designer_demo` 任务返回 `200` 成功取消！** | **FAIL** (**P1-1**) |
| **ADV-10** | 绕过 API 直接调用 `CopilotToolRegistry.invoke`（`VIEWER` 调 L3） | 临时脚本 | 抛出 `PolicyDeniedError: INSUFFICIENT_ROLE_PERMISSION` 且留痕 | **PASS** |
| **ADV-11** | 嵌套/大小写/别名脱敏绕过 + 161 字符超长 `X-Request-ID` | 临时脚本 HTTP | `req_id_echoed_len=161`；**`X-API-KEY` / `JWT` / `auth` / `pwd` 全部泄漏 (`true`)**；仅 `Bearer` 被正则拦住 | **FAIL** (**P1-3, P1-5**) |
| **ADV-12** | 工具执行成功但 DB 结果提交失败（真实 `kill -9` 崩溃窗口） | 代码静态审计 | `NOT_RUN`（静态确认会遗留 `STARTED` 且下次重入触发 `IntegrityError`） | **`NOT_RUN`** (**P0-3**) |
| **ADV-13** | 完结任务响应中的 `pending_approval_id` 准确性 | 临时脚本 HTTP | `status: SUCCEEDED`, `pending_approval_id: "apr_478abd..."`（未过滤 `PENDING`） | **FAIL** (**P1-4**) |

---

## 三、现有 38 条旧 API 兼容性审计结论

- **TestClient 进程内回归**：前序 180 项旧测试全通过（`main.py` 仅在所有响应附加 `X-Request-ID` 响应头，未修改旧路由路径、请求/响应体或旧鉴权逻辑）。
- **Live `:8080` 实机进程兼容性**：**`NOT_VERIFIED`**——当前运行在 `127.0.0.1:8080`（PID 14984）的仍是 Phase 0 前启动的旧进程（仅 38 条路由，`COPILOT_ROUTES_IN_LIVE_8080=0`），从未以新代码实机重启并联合回归 38+10 条路由。
- **UE 5.9 PIE 端到端兼容性**：**`NOT_RUN`**（编辑器离线）。
