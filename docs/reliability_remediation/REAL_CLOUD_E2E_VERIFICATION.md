# 真实云端 `qwen3.7-plus` 单任务端到端闭环实证报告（REAL_CLOUD_E2E_VERIFICATION）

- **执行脚本**：`scripts/verify_real_cloud_unified_loop.py`
- **原始脱敏账本**：`artifacts/phase_d9_unified_loop/real_cloud_e2e_verification.json`
- **裁决状态**：**`VERIFIED`**（`is_mock = false`，`billing_mode = "REAL_CLOUD"`，`0` 密钥/请求头泄露，正式 `data/releases/active_release.json` SHA-256 零变动）

---

## 一、实测账本与预算结算摘要

| 字段 | 实测值 |
| :--- | :--- |
| `is_mock` | `false` |
| `model_name` | `qwen3.7-plus`（`http2=False`、`trust_env=False`、未传 `enable_thinking: False`） |
| `billing_mode` | `REAL_CLOUD` |
| `approval_mode` | `explicit_verification`（显式验证审批回调，非默认自动审批） |
| `loop_status` | **`PUBLISHED_VERIFIED`** |
| `reservation_id` | **`res_fad36ff1277d`** |
| `budget_status` | **`SETTLED`** |
| `reserved_usd` | **`\$0.0003198`**（调用前双桶原子预留，Task 上限 `\$0.10` / Global 上限 `\$0.20`） |
| `actual_prompt_tokens` | `285` |
| `actual_completion_tokens` | `1,134` |
| `actual_usd` | **`\$0.00034433`**（约 `¥0.0025`，按真实返回 `usage` 如实结算，未截断） |
| `elapsed_sec` | `20.01 s` |
| `rollback_verification` | 沙盒指针确定性回滚至 `rel_sandbox_baseline_v0` 验证通过 |
| `official_active_release_untouched` | **`true`**（前后 SHA-256 均为 `037A0FCA6EBD850622084154F24D51D456F59BACCD63673062497D4AC19DF65A`） |

---

## 二、全链路闭环验证路径

`SQLite BEGIN IMMEDIATE 受理` → `调用前 Task+Global 双桶原子预留 (REAL_CLOUD, max_tokens=1024)` → `真实云端 qwen3.7-plus 生成合法 JSON 补丁 (CARD_ClockShield.shield 7->8)` → `SecurityGuard 密钥扫描 + 6+5 BalancePatchValidator + 真实 4 策略 Paired CRN fast_gate (CRN_GATE_PASSED)` → `显式审批` → `隔离沙盒候选 Release 发布 + SHA-256 校验` → `真实 usage 落盘 SETTLED` → `确定性沙盒指针回滚恢复`。
