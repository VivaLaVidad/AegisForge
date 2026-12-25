# Phase 2 已知局限与后续阶段边界（Known Limitations）

> **诚实声明**：Phase 2 仅完成了 `RT-03`（调用前原子预算预留、结算与计费崩溃安全）以及耦合的 `C-01 / C-03 / C-05` 加固。以下局限客观存在，绝不因 57/57 专项测试通过而宣称整个可靠性整改或全仓回归已完成。

---

## 一、Phase 2 自身边界与诚实局限

1. **外部云端供应商计费不可逆**：SQLite 权威账本可保证调用前阻断与 `max_tokens` 硬上限，但一旦网络请求发出后进程崩溃、超时或断连，供应商侧已完成的推理计费无法在本地回滚。系统只能将其保守冻结为 `BILLING_UNKNOWN_HELD` 防止预算泄露，并依赖运维人员核对供应商账单后通过 `reconcile_billing()` 收敛。
2. **仅验证了离线确定性与模拟故障，0 次真实付费云端调用**：按本轮红线禁止调用付费云端 API，因此 `OpenAICompatibleBalanceProvider` 的 `max_tokens` 透传、缺凭据分类及 HTTP 错误分级均由离线单元测试与模拟响应验证，未对真实云端供应商发起 HTTP 请求。
3. **测试范围限于 Phase 2 + Phase 1 专项集（57 项）**：按授权未运行全仓 398+ 项回归测试（避免污染待 Phase 8 处理的 4 个历史副产物文件），全仓回归留待 Phase 8 统一执行。
4. **Prompt Token 预估为保守启发式**：`estimate_prompt_tokens()` 采用按字节/字符保守上界估算（离线零外部 tokenizer 依赖），不保证与特定云端模型 BPE tokenizer 逐 token 精确一致；若真实费用超出预留，由 `settle_budget_reservation()` 按真实 `actual_usd` 补记并触发 `BUDGET_OVERRUN_SETTLED` 熔断兜底。

---

## 二、明确延后至后续阶段处理的问题

| 归属阶段 | 遗留项 | 当前状态 |
| :---: | :--- | :--- |
| **Phase 3** | `RT-04`（全量持久化、错误重试分级与独立 HITL 并发路径 **C-02**） | 尚未实施 |
| **Phase 4** | `RT-05`（`isolation.py` Windows 文件锁保守所有权与 PID 重用整改） | 尚未实施（`isolation.py` 本轮零改动） |
| **Phase 5** | `RT-06`（Read-before-Write 强制写入门禁） | 尚未实施 |
| **Phase 6** | `RT-02`（UE5 六层验证语义重构与独立真机验证） | 尚未实施 |
| **Phase 7** | `RT-07`（完整 8-Bot Paired CRN 评测升级与退化阻断） | 尚未实施 |
| **Phase 8–10** | 4 个历史副产物清理、**C-04** 发布后回滚三表一致性检查、全仓回归、招聘矩阵与对外简历同步、`main` 合并与 GitHub 推送门禁评审 | **保持 `BLOCKED`**，待前置阶段完成后推进 |
