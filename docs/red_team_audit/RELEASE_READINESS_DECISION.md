# 发布准备度与最终裁决书（Release Readiness Decision）

> **适用分支**：`feat/95plus-unified-balance-loop`（基线 `8e0e044`）  
> **裁决标准**：严格使用 `VERIFIED` / `VERIFIED_WITH_LIMITATIONS` / `NOT_VERIFIED` / `FAILED` / `BLOCKED`

---

## 一、任务书第十节 10 项核心裁决（逐条明示）

| # | 终审核心问题 | 裁决状态 | 简明证据依据 |
| :---: | :--- | :---: | :--- |
| 1 | **本次工程升级是否真实完成？** | **`VERIFIED_WITH_LIMITATIONS`** | 源码（`isolation.py`、`hitl_gates.py`、`unified_balance_loop.py`、`run_unified_balance_loop.py`）、11 项新测试与 10 份文档确实存在且跑通，但红队查出 **RT-01（`request_gate` 覆写 `UNKNOWN`）**、**RT-03（调用后才检预算）**、**RT-04（非原子写盘/锁前幂等竞态）**、**RT-05（Windows 权限误判）** 与 4 个误脏时间戳文件，尚未达生产合并标准。 |
| 2 | **统一闭环是否真实打通？** | **`VERIFIED_WITH_LIMITATIONS`** | 单命令 CLI 确实串通了 `FileLockGuard` → `FakeDeterministicBalanceProvider` → `SecurityGuard` → `BalancePatchValidator` → 真实 `resolver.py` mini-CRN → `HITLGateController` → 沙盒 `ContentReleaseManager` → CPython `RuntimeContentRegistry` → 指针回滚 → Trace 落盘。但 `WorktreeTransaction` 未接入、`ReadBeforeWriteSnapshot` 仅采样未校验写入、且存在 RT-01/03/04 缺陷。 |
| 3 | **是否真正使用了 LLM？** | **`NOT_VERIFIED`（本轮新闭环） / `VERIFIED`（历史基线）** | 本轮新闭环 CLI 与 11 项测试 **100% 运行 `fake_deterministic`**，`OpenAICompatibleBalanceProvider` 本轮零实跑；真实云端 `qwen3.7-plus` 调用证据来自历史 `2026-12-23` 的 `pass_k_eval_summary.json`（24 次实测），并非本轮新闭环产出。 |
| 4 | **是否真正进入 UE5？** | **`NOT_VERIFIED`（本轮新闭环） / `VERIFIED_WITH_LIMITATIONS`（历史基线）** | 本轮 `ue5_loader_verified=true` 仅在常规 CPython 3.12 进程运行纯 stdlib 适配器（A+B 层），**零 `UnrealEditor.exe` 进程参与**；真实 UE5 编辑器资产校验（60/60）与 PIE 运行（12.75s 采样 + MP4）属历史 Phase D5 证据，且 F 层独立 Shipping `.exe` 仍 `BLOCKED`。 |
| 5 | **是否存在测试覆盖不足？** | **`VERIFIED`（明确存在覆盖不足）** | 398 项 `pytest` 确实全部通过（0 failed / 0 skipped），但包含 **0 实时真 LLM 测试、0 实时 UE5 进程测试**；新增 11 项测试漏测了“崩溃后重入 `loop.execute(req)`”“调用前预算阻断 (`call_count==0`)”“多进程抢锁竞争”“`inject_publish_hook` 抛错恢复”四项关键场景。 |
| 6 | **简历哪些内容可以保留？** | **`VERIFIED`** | 4 正交角色、10/10 设计安全红队、真实云端 `qwen3.7-plus` 分层评测（`Pass@1 37.5%→66.7%`、`pass^3 75.0%`、0/24 逃逸、`32/32` 确定性层）、12/12 合成 SSIM 门禁、Playwright 看板验收、UE 5.9 AssetRegistry 60/60、57/57 程序化纹理质检、400 局共享内核 CRN、10 起 Failure Cases、1600×903 短时 PIE 采样、OpsPilot 328 SQLite / 17 skipped。 |
| 7 | **哪些内容需要降级描述？** | **`VERIFIED`（需改写 4 处）** | ① “UE 5.9 SHA-256 加载校验” → 降级为“纯 stdlib Release 适配器离线 SHA-256 校验（与 UE 5.9 端同源）”；② “一键回滚” → 降级为“沙盒候选指针原子回滚”；③ “`UNKNOWN` 态幂等对账” → 修复 RT-01 与原子写盘前必须删去或降级；④ “`398` 项回归 / 统一闭环 / 陈旧锁” → 合入并推送 `main` 前不可出现在对外简历中（对外请先沿用与公开 `main` 一致的 `387` 项）。 |
| 8 | **是否允许合并到 `main`？** | **`BLOCKED`** | 存在 P0 故障恢复漏洞（RT-01：`request_gate` 覆写 `UNKNOWN`）、P1 预算后置漏洞（RT-03）、非原子持久化（RT-04）、Windows 锁误判风险（RT-05）、`ue5_loader_verified` 语义误导（RT-02）及 4 个未记录时间戳改动，**必须先修复再合并**。 |
| 9 | **是否允许推送 GitHub？** | **`BLOCKED`** | 同第 8 条，当前分支更改尚未提交且含待修缺陷与测试污染文件，禁止在未修复前推送至公开 `origin/main`。 |
| 10 | **是否可以开始正式投递？** | **`VERIFIED_WITH_LIMITATIONS`** | **分轨放行**：① **若今天立即投递**：请直接投递与当前公开 GitHub `main` (`8e0e044` / `387 passed`) 100% 一致的 **v2.0 主简历 `D:\Workspace\Resume_v2_Audit_Package\04_RESUME_FINAL_MAIN.pdf`**（避免面试官核对 GitHub 发现找不到 `398` 与 `unified_balance_loop.py`）；② **若投递 v3.0 `RESUME_FINAL.pdf`**：须先完成下方合并前阻断修复清单、降级 3 处简历措辞并推送至 GitHub `main`。 |

---

## 二、解除 `BLOCKED` 合并/推送门禁的最小修复清单（供后续授权执行，本轮绝不自动实施）

1. **修复 RT-01（`hitl_gates.py`）**：`request_gate()` 与 `approve()` 检测到前态为 `UNKNOWN_PENDING_RECONCILIATION` 或 `execution_status == "IN_PROGRESS"` 时强制抛 `ReconciliationRequiredError`，严禁覆写；并在 `test_95p_07` 增加“重启后重调 `loop.execute(req)` 被阻断”的回归断言。
2. **修复 RT-03（`unified_balance_loop.py`）**：在调用 `self.provider.generate()` 之前先按输入消息估算 Token + `max_output_tokens` 做前置预算门禁校验，调用后再按实耗对账，并在 `test_95p_08` 断言 `provider.call_count == 0`。
3. **修复 RT-04（`hitl_gates.py` + `unified_balance_loop.py`）**：将 `HITLGateController._save()` 与 `_save_idempotency()` 改为临时文件 + `os.replace()` 原子写盘；把幂等检查移入 `FileLockGuard` 临界区内；区分终态缓存与可重试瞬时错误；修正 `_write_trace()` 先赋 `result.trace_path` 再序列化。
4. **修复 RT-05（`isolation.py`）**：Windows `_is_pid_alive()` 在 `OpenProcess` 返回 `0` 时检查 `ctypes.GetLastError() == 5 (ERROR_ACCESS_DENIED)` 返回 `True`（宁可保守拒绝，绝不误删活锁）；`release()` 校验锁文件内 `pid == os.getpid()` 后再删除。
5. **修复 RT-02（命名与简历同步）**：将 `ue5_loader_verified` 改为 `release_adapter_verified`（并附 `executed_inside_ue5: false`），还原 4 个测试副产物时间戳文件，规范提交并推送 `main`，再同步刷新 v3.0 简历措辞。

---

## 三、最终独立评分备案

- **AegisForge 项目独立红队评分**：**`85.5 / 100`**（未沿用上轮 `91.7`）
- **`RESUME_FINAL.pdf` 独立红队评分**：**`88.0 / 100`**（未沿用上轮 `95.5`）
- **本轮只读审计结束，按纪律立即停止，不自动开启下一轮开发。**
