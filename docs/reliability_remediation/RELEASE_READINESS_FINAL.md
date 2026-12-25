# AegisForge Phase 3–10 终极可靠性收尾与发布准入终审报告（RELEASE_READINESS_FINAL）

- **审定日期（UTC）**：`2026-12-25`
- **工作分支**：`feat/95plus-unified-balance-loop`
- **当前 HEAD**：`8e0e0442e28725773ae5ec563b5f4191e8b22caf`（与 `origin/main` 相同，未执行 commit / merge / push / tag）
- **最终发布准入裁决**：**`VERIFIED_WITH_LIMITATIONS`**（所有核心 P0/P1 红队工程整改 `RT-01`–`RT-08` 与 `C-01`–`C-05` 已实测关闭，全仓 **`455 passed, 0 failed, 0 skipped`**，真实 UE 5.9 `UnrealEditor-Cmd.exe` Layer C 实测 **`PASS`**，8 项核心冻结资产 100% 零漂移；存在明确记录的非核心外部运行边界：`Real LLM = NOT_RUN`、`UE5 Layer D/E/F = NOT_RUN`、`HUMAN_PLAYTESTED = NOT_VERIFIED`；因当前工作区仍有未提交变更且 `origin` 当前为 HTTPS，**需用户本人先完成审阅、提交、切换/核验 SSH 远端后再合并推送**）

---

## 一、RT-01 至 RT-08 与 C-01 至 C-05 全量状态表

| 编号 | 问题 | 修复文件 | 测试编号 | 实际证据 | 最终状态 | 剩余限制 |
| :---: | :--- | :--- | :--- | :--- | :---: | :--- |
| **RT-01** | UNKNOWN 状态可被普通入口覆盖 | `state_store.py`, `hitl_gates.py`, `unified_balance_loop.py` | `P1-01..06`, `P1-22`, `test_95p_07` | `phase1_green_targeted_tests.log`, `phase8_full_repo_pytest.log` | **`VERIFIED`** | 无绕过路径 |
| **RT-02** | UE5 验证语义误导 | `unified_balance_loop.py`, `run_unified_balance_loop.py`, `scripts/verify_ue5_release_runtime.py` | `P6-01..05` + 真实 UE 5.9 Layer C | `ue5_process_verification.json` (PID `6432`, `5.9.0`, `PASS`), `phase6_ue5_process_verify.log` | **`VERIFIED_WITH_LIMITATIONS`** | Layer A/B/C PASS；Layer D/E/F = `NOT_RUN` |
| **RT-03** | 预算调用后检查 | `state_store.py`, `model_router.py`, `unified_balance_loop.py` | `P2-01..12` | `phase2_green_targeted_tests.log`, `phase8_full_repo_pytest.log` | **`VERIFIED_WITH_LIMITATIONS`** | 0 次真实付费云端调用；外部供应商已产生费用不可逆 |
| **RT-04** | 非原子持久化、HITL 竞态与 Trace | `state_store.py`, `hitl_gates.py`, `unified_balance_loop.py` | `P3-01..04`, `P2-14` | `phase3_5_green_targeted.log`, `phase8_full_repo_pytest.log` | **`VERIFIED_WITH_LIMITATIONS`** | SQLite 与文件系统间非分布式事务（靠意图+对账收敛） |
| **RT-05** | Windows 进程探测与文件锁所有权 | `state_store.py`, `isolation.py` | `P4-01..05`, `test_95p_09` | `phase3_5_green_targeted.log`（含真实 `spawn` `os._exit(99)` 与 3 进程恢复） | **`VERIFIED_WITH_LIMITATIONS`** | POSIX 平台无进程创建时间，保守走 `UNKNOWN` |
| **RT-06** | Read-before-Write 写入守卫与隔离边界 | `isolation.py`, `unified_balance_loop.py` | `P5-01..04` | `phase3_5_green_targeted.log`（含真实 Windows NTFS Junction 拦截） | **`VERIFIED_WITH_LIMITATIONS`** | 应用级 `ControlledWriteGuard` 非 OS 级进程沙盒 |
| **RT-07** | 简化 mini-CRN 升级真实 8 策略退化门禁 | `unified_balance_loop.py`（复用 `phase14_eight_bot_benchmark.py`） | `P7-01..06` + 160 局 `full_crn` + 48 局负向控制 | `crn_8bot_full_summary.json`, `phase6_7_green_targeted.log` | **`VERIFIED`** | D5 剑胚版本下独立加载 `rel_p15` 跑 `d2_balance=True` 通关率偏高，已采用配对相对退化阈值 |
| **RT-08** | 发布后崩溃恢复与重复发布防护 | `state_store.py`, `unified_balance_loop.py` | `P1-09..20`, `P1-23` | `phase1_green_targeted_tests.log`, `phase8_full_repo_pytest.log` | **`VERIFIED`** | 崩溃窗口依赖物理证据对账收敛 |
| **C-01** | Trace 写入先于 SQLite 提交 | `unified_balance_loop.py` | `P2-14` | 全退出路径 SQLite 提交在前、`_write_trace_safe()` 在后 | **`VERIFIED`** | — |
| **C-02** | HITL 并发 TOCTOU | `state_store.py`, `hitl_gates.py` | `P3-01`, `test_95p_07` | 6 线程并发仅 1 胜出；`reconcile_unknown` 禁止绕过 SQLite | **`VERIFIED`** | — |
| **C-03** | 缺失租约审计被异常回滚 | `state_store.py` | `P2-14` | 先提交 `LEASE` 审计行再抛 `ExecutionBlockedUnverifiedError` | **`VERIFIED`** | — |
| **C-04** | 发布校验失败回滚三表不一致 | `state_store.py`, `unified_balance_loop.py` | `P3-02` | `commit_rollback_intent` + 物理验证 + 三表同步提交 + 崩溃对账 | **`VERIFIED_WITH_LIMITATIONS`** | 同 RT-04 跨资源窗口说明 |
| **C-05** | 慢 LLM 调用过期租约抢占 | `state_store.py`, `unified_balance_loop.py` | `P2-10`, `P2-13` | 活跃/未知预留阻断抢占，死进程冻结 `ORPHAN_RESERVED_FROZEN` | **`VERIFIED`** | — |

---

## 二、Batch 1–3 验收摘要

| 批次 | 修改/新增核心文件 | 红灯结果 | 绿灯结果 | 原始日志 | 批次状态 |
| :---: | :--- | :---: | :---: | :--- | :---: |
| **Batch 1 (RT-04/05/06)** | `state_store.py`, `hitl_gates.py`, `isolation.py`, `unified_balance_loop.py`, `__init__.py`, `test_phase3_to_5_reliability_hardening.py`, `test_95plus_unified_balance_loop.py` | `11 failed, 2 passed` | `70 passed, 0 failed, 0 skipped` | `phase3_5_red_before_fix.log`, `phase3_5_green_targeted.log` | **`VERIFIED_WITH_LIMITATIONS`** |
| **Batch 2 (RT-02/07)** | `unified_balance_loop.py`, `run_unified_balance_loop.py`, `verify_ue5_release_runtime.py`, `test_phase6_to_7_ue5_truth_and_crn.py` | `7 failed` | `7 passed, 0 failed, 0 skipped` + UE 5.9 Layer C `PASS` + 160 局 CRN | `phase6_7_red_before_fix.log`, `phase6_7_green_targeted.log`, `phase6_ue5_process_verify.log` | **`VERIFIED_WITH_LIMITATIONS`** |
| **Batch 3 (Phase 8–10)** | `test_phase14_baseline_protection.py`, `test_phase15_product_quality.py`, `README.md`, `AGENTS.md`, `JOB_REQUIREMENT_2026_MATRIX.md`, 7 份新报告 | N/A | **全仓 `455 passed, 0 failed, 0 skipped`** + 脱敏扫描 `all_clean=true` | `phase8_full_repo_pytest.log`, `repo_release_audit_sprint.json` | **`VERIFIED_WITH_LIMITATIONS`** |

---

## 三、权威八维综合评分（严格引用并复算）

- **权威评分模型来源**：`docs/red_team_audit/RED_TEAM_FINAL_AUDIT.md`（Section 6.1，8 维权重之和 `15+15+15+15+15+10+10+5 = 100`）。
- **历史算术偏差备忘**：原红队报告正文总分写为 `85.5`，但将其 8 项分项直接相加实际为 `12.2 + 12.0 + 13.5 + 12.0 + 13.0 + 8.3 + 6.5 + 4.0 = 81.5`。本轮严格以 Python 复算每项之和，杜绝算术不一致。

| 评价维度 | 权重 | 历史红队分 | 本轮复审分 | 依据与扣分保留项 |
| :--- | :---: | :---: | :---: | :--- |
| Agent 架构与真实性 | 15 | 12.2 | **13.5** | 统一闭环 + SQLite 7 表状态机 + 预算预留落地；扣 1.5：本轮 Real LLM 未付费实跑（`NOT_RUN`） |
| Harness 与安全治理 | 15 | 12.0 | **14.5** | RT-01/03/04/05/06/08 与 C-01..05 全部实测关闭；扣 0.5：应用级 WriteGuard 非 OS 沙盒 |
| 游戏研发业务价值 | 15 | 13.5 | **14.2** | 复用真实 8 策略 10 层运行时 Paired CRN + 负向控制阻断；扣 0.8：外部真人试玩为 0 |
| UE5 运行时与闭环落地 | 15 | 12.0 | **13.5** | 真实 UE 5.9 `UnrealEditor-Cmd.exe` Layer C 实测 PASS，A–F 六层诚实拆解；扣 1.5：Layer D/E/F 本轮 `NOT_RUN` |
| 评测体系与可信度 | 15 | 13.0 | **14.2** | 全仓 455/455 零跳过、多进程+崩溃注入+负向控制齐备；扣 0.8：含 0 本轮实时云端 LLM |
| 工程质量与可复现性 | 10 | 8.3 | **9.2** | 8 项核心冻结资产零漂移、脱敏 `all_clean=true`、67 行 `AGENTS.md`；扣 0.8：分支尚未提交且 `visual_regression_gate_last_run.json` 仍有 1 处测试时间戳刷新 |
| 游戏成品观感与体验 | 10 | 6.5 | **6.5** | 本轮未改动美术与试玩，原样保留历史评分（`HUMAN_PLAYTESTED = NOT_VERIFIED`） |
| 展示与简历可验证性 | 5 | 4.0 | **4.4** | 完成简历逐条证据审计与招聘矩阵来源标注；扣 0.6：待人工合入 `main` 后同步正式简历 |
| **独立复算总分** | **100** | *81.5 (原报85.5)* | **`90.0 / 100`** | **公式：`13.5 + 14.5 + 14.2 + 13.5 + 14.2 + 9.2 + 6.5 + 4.4 = 90.0`（Python 复算一致）** |

---

## 四、16 个发布准入问题逐项回答

1. **初始 Git 分支、HEAD 与工作区是否完整记录？** — `VERIFIED`。已落盘 `artifacts/phase_final_sprint/INITIAL_WORKSPACE_INVENTORY.json` 与 `FINAL_SPRINT_BASELINE.md`（`feat/95plus-unified-balance-loop` @ `8e0e0442e28725773ae5ec563b5f4191e8b22caf`）。
2. **Phase 0 / 1 / 2 历史证据是否完整、一致、零覆盖？** — `VERIFIED`。13 份历史报告与 6 份红队审计 SHA-256 前后 100% 零变化（`historical_reports_drifted = []`）。
3. **13 项受保护资产是否具有完整 SHA-256 基线且收工零漂移？** — `VERIFIED_WITH_LIMITATIONS`。8 项核心冻结资产（2 `.umap`、`resolver.py`、`sword_forge.py`、`active_release.json`、`visual_baseline_sha256_manifest.json`、`release_manager.py`、`runtime_release_adapter.py`）与 3 项历史副产物（`content_agent_ledger.json`, `repo_release_audit.json/.md`）100% 零漂移；`isolation.py` 为 Batch 1 授权修改；`visual_regression_gate_last_run.json` 在全仓回归期间由既有视觉门禁测试刷新时间戳（已如实记录，未擅自还原）。清单见 `artifacts/phase_final_sprint/protected_assets_manifest.json`。
4. **RT-01 UNKNOWN 是否仍能被普通入口绕过？** — `VERIFIED`。`execute()`、`request_gate()`、`approve()`、`require_approved()`、`reconcile_unknown()`（SQLite 关联请求）全部阻断（`P1-01..03`, `P3-01`, `test_95p_07`）。
5. **RT-08 发布后崩溃恢复与物理证据对账是否可靠？** — `VERIFIED`。`P1-09..20`, `P1-23` 全绿。
6. **RT-03 双桶预算是否调用前原子预留且未知账单冻结？** — `VERIFIED_WITH_LIMITATIONS`。`P2-01..12` 全绿（离线模拟 + 真多进程）；真实云端付费未测（`NOT_RUN`）。
7. **RT-04 HITL、SQLite、Trace、原子文件写入是否可靠？** — `VERIFIED_WITH_LIMITATIONS`。`P3-01..04`, `P2-14` 全绿；跨资源边界已明示。
8. **C-02 HITL 并发迁移是否消除 TOCTOU？** — `VERIFIED`。`P3-01` 6 线程并发严格仅 1 胜出。
9. **C-04 发布回滚后三表是否一致且处理跨资源崩溃？** — `VERIFIED_WITH_LIMITATIONS`。`P3-02` 覆盖干净回滚三表一致与回滚后崩溃对账收敛。
10. **RT-05 Windows 三态进程探测、PID 重用和锁所有权是否通过实测？** — `VERIFIED_WITH_LIMITATIONS`。`P4-01..05` 含真实 Windows `spawn` `os._exit(99)` 与 3 进程恢复通过；POSIX 限保守 `UNKNOWN`。
11. **RT-06 WriteGuard 是否覆盖统一闭环写入路径并诚实描述边界？** — `VERIFIED_WITH_LIMITATIONS`。`P5-01..04` 含真实 NTFS Junction 拦截与基线漂移拦截；已明确非 OS 沙盒。
12. **RT-02 UE5 A–F 各层实际验证到哪一级？** — `VERIFIED_WITH_LIMITATIONS`。A/B/C 为 `PASS`（C 层真实 `UnrealEditor-Cmd.exe` UE 5.9.0 PID `6432` 加载 `rel_cand_ue5_layerc_probe_v1` 且 `CARD_ClockShield.shield == 8`）；D/E/F 为 `NOT_RUN`。
13. **RT-07 多策略 Paired CRN 是否复用权威内核并识别负向控制？** — `VERIFIED`。`P7-01..06` + 160 局 8 策略 `full_crn` + 48 局破坏性负向控制触发 `CRN_REGRESSION_BLOCKED`（0 HITL / 0 Publish）。
14. **各测试集真实结果分别是多少？** — `VERIFIED`。Phase 1: `23/0/0/0`；Phase 2: `14/0/0/0`；Batch 1: `13/0/0/0`；Batch 2: `7/0/0/0`；全仓 pytest: **`455 passed, 0 failed, 0 skipped, 0 errors`**（`phase8_full_repo_pytest.log`）。
15. **四个历史副产物、敏感信息、本机路径和公开仓库内容是否经过审查？** — `VERIFIED`。`repo_release_audit_sprint.json` 扫描 650 个跟踪文本文件：`all_clean=true`、`plaintext_secret_leaks=0`、`personal_user_path_hits=0`、`env_file_tracked=false`；`github_push_audit` 检查 `broken_links_count=0`、`license_exists=true`。
16. **文档与简历证据是否一致？是否允许人工提交、合并和推送？** — `VERIFIED_WITH_LIMITATIONS`。README、AGENTS（67 行）、招聘矩阵、简历修订建议均已对齐实测证据；**在用户审阅工作区修改、完成提交并确认 SSH 远端后，允许人工合并至 `main` 并推送**。

---

## 五、进程清理核验

- **本轮启动外部引擎进程**：`UnrealEditor-Cmd.exe` 共 2 次（首次探针 PID `26540`、二次验证 PID `6432`），均正常退出码 `0` 自行结束。
- **本轮残留进程数**：**`0`**（`UnrealEditor* / uvicorn / pytest` = `0`）。
- **开工前已有用户进程**：开工前为 `0`，未触碰或终止任何非本轮进程。

---

## 六、人工审阅与前置检查命令（因当前工作区含未提交变更且 `origin` 为 HTTPS，仅提供安全检查命令）

> **重要**：当前分支 `feat/95plus-unified-balance-loop` 存在未提交改动，且 `git remote -v` 显示 `origin` 当前为 HTTPS（`https://github.com/VivaLaVidad/AegisForge.git`），按规则本报告**不提供一键合并推送命令**。请先依次执行以下检查命令确认无误后再由你本人决定是否提交、合并与推送：

```powershell
Set-Location D:\Workspace\AegisForge

# 1. 核对当前分支、未提交文件与完整 diff
git branch --show-current
git status --short
git diff --stat

# 2. 确认远端 URL（如需 SSH 推送，请先切换为 git@github.com:VivaLaVidad/AegisForge.git 并测试 ssh -T）
git remote -v
ssh -T git@github.com

# 3. 确认远端 main 无分叉且标签 v1.1.0-reliability 尚未存在
git fetch origin
git rev-list --left-right --count HEAD...origin/main
git tag -l v1.1.0-reliability

# 4. 在你审阅完所有改动并手动 git add / git commit 后，合并至 main 前再次复跑全仓回归：
python -m pytest tests/ -q --tb=short
```
