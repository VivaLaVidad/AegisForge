# 简历逐句证据红队核验表（Resume Claim Verification）

> **审查对象**：`D:\Workspace\Resume_v3_95plus_Package\` 下的 `RESUME_FINAL.md`、`RESUME_FINAL.pdf`、`RESUME_FINAL.docx`、`RESUME_EVIDENCE_AUDIT.md`、`JOB_COMPETITIVENESS_REPORT.md`  
> **一致性核查**：`RESUME_FINAL.md`、`RESUME_FINAL.pdf`（1 页 A4，354 KB）与 `RESUME_FINAL.docx`（19 段落，135 KB）正文内容完全一致。  
> **红队铁律**：**凡仅存在于本地未提交分支、与公开 GitHub `main` (`8e0e044`) 不一致，或存在底层红队缺陷（RT-01..RT-06）的表述，一律严格标注局限或 `UNVERIFIED_ON_PUBLIC_MAIN`，绝不盲目放行。**

---

## 一、逐句核验总矩阵

| # | 简历描述（原文摘录） | 源码证据 | 测试证据 | 运行证据 | 真实性裁决 | 处理建议 |
| :---: | :--- | :--- | :--- | :--- | :---: | :--- |
| 1 | 2026 届软件工程本科（福建理工大学、CET-6、校卫队作训部部长） | 非代码个人履历信息 | N/A | 沿用用户既有简历源 | **UNVERIFIED（个人自述，非代码项）** | 保留（由候选人自行确保学历/证书真实） |
| 2 | 收敛架构为 4 个正交角色 | `apps/forge_harness/model_router.py:25-51` (`AGENT_ROLES`) | `test_d7_05` | 公开 `main` 已包含 | **VERIFIED** | 保留 |
| 3 | 落地 Git Worktree 事务隔离 | `apps/forge_harness/isolation.py:194-293` (`WorktreeTransaction`) | `test_d7_02` | `artifacts/phase_d7/worktree_rollbacks/` | **VERIFIED_WITH_LIMITATIONS** | **降级澄清**：不要暗示已接入 `UnifiedBalanceClosedLoop`（当前为独立事务原语，闭环采用沙盒目录隔离） |
| 4 | FileLock（含死进程陈旧锁 TTL 自动恢复） | `apps/forge_harness/isolation.py:45-185`（**仅在本地未提交分支**） | `test_95p_09`（单进程模拟） | 本地 `pytest` 通过；**GitHub `main` 上不存在** | **VERIFIED_WITH_LIMITATIONS（公开仓 `UNVERIFIED`）** | 须先修复 Windows `OpenProcess` 权限判断并推送至 `main` 后再写入投递简历 |
| 5 | Read-before-Write SHA-256 快照 | `apps/forge_harness/isolation.py:204-255` | `test_d7_01` | 公开 `main` 已包含；但在 `UnifiedBalanceClosedLoop` 中**仅采样未拦截写入** | **VERIFIED_WITH_LIMITATIONS** | 不可表述为“已拦截统一闭环全部写入” |
| 6 | 3 道 HITL 硬门禁（支持审批后崩溃 `UNKNOWN` 态幂等对账） | `apps/forge_harness/hitl_gates.py:118-249`（**仅在本地未提交分支**） | `test_d7_04`, `test_95p_07` | **存在 RT-01 P0 漏洞**：重入 `execute()` 时 `request_gate()` 会覆写 `UNKNOWN` 态，且 `_save()` 非原子 | **FAILED（当前实现有漏洞，且公开仓 `UNVERIFIED`）** | **必须修复 RT-01 与原子写盘并合入 `main` 后才能写入**，否则直接删去括号内 `UNKNOWN` 态宣称 |
| 7 | 构建统一平衡闭环串联幂等受理、6 静态 + 5 Tier-2 护栏、共享内核 Paired CRN、隔离候选 Release 与纯 stdlib UE 5.9 SHA-256 加载校验及一键回滚，覆盖 11 项故障注入测试 | `unified_balance_loop.py`、`run_unified_balance_loop.py`（**仅在本地未提交分支**） | `test_95p_01..11`（11 passed） | CLI 仅跑 `fake_deterministic`；mini-CRN 胜率 `0.0`；“UE 5.9 SHA-256 加载校验”实为 **CPython 离线运行纯 stdlib 适配器（零 UE5 进程）**；回滚仅限**沙盒指针级回滚** | **VERIFIED_WITH_LIMITATIONS（公开仓 `UNVERIFIED`）** | **必须降级措辞**并推送 `main`：① 改为“纯 stdlib Release 适配器离线 SHA-256 校验（与 UE 5.9 端同源）”；② 改为“隔离候选指针确定性回滚”；③ 补齐预算前置与 RT-01 修复 |
| 8 | 配套三级路由 `$0.50` 硬熔断（基于 24 次真实 Token 画像的 100 步消融模拟估算降本 89.9%） | `model_router.py:55-233`、`unified_balance_loop.py:555` | `test_d7_05`, `test_95p_08` | `model_routing_ablation.json`（明确标注模拟）；但统一闭环中熔断在调用**之后**触发（RT-03） | **VERIFIED_WITH_LIMITATIONS** | 模拟口径表述合格；但需修复统一闭环“调用前预估熔断”以防面试代码深挖 |
| 9 | 10 类设计越权红队 10/10 拦截 | `security_guard.py`、`eval_security_redteam.py` | `test_d7_06` | `security_redteam_report.json`（公开 `main` 已包含） | **VERIFIED** | 保留（已准确限定为“10 类设计越权红队”） |
| 10 | 真实云端 `qwen3.7-plus`（`is_mock=false`）24 例对抗逃逸 0/24（`Pass@1 37.5% → Pass@3 66.7%`）；8 题 × 3 轮独立实测 `Attempt-1 45.8% → Pass@3 87.5%`、严格 `pass^3 75.0%`（6/8），确定性工具链校验层 32/32 | `phase14_balance_agent.py:525-880`、`eval_pass_k_stability.py`、`run_gamebench_v1.py` | `test_d7_07` | `eval_summary_qwen37_plus.json`、`pass_k_eval_summary.json`、`gamebench_v1_report.json`（均在公开 `main`） | **VERIFIED** | **强保留**（全简历证据最扎实、口径最严谨的核心亮点） |
| 11 | 基于真实 16:9 截图的 12 类合成视觉故障 SSIM 门禁检出 12/12（0/4 误报、单帧均值 77.9 ms），Playwright 看板回归 0 报错 | `visual_regression_gate.py`、`verify_monitor_playwright.py` | `test_phase_d5_*` | `visual_regression_benchmark.json`、`playwright_monitor_audit.json`（公开 `main`） | **VERIFIED** | 保留（已诚实限定“合成视觉故障”） |
| 12 | 基于 UE 5.9 PythonScriptPlugin、AssetRegistry 与 GameThread 串行队列实现 JSON 规则资产校验（60/60 资产通过）及 57 张程序化 UI 纹理零 LLM 质检（57/57） | `ue_asset_validator.py`、`asset_qa_validator.py`、`isolation.py` | `test_d7_03`, `test_phase_d5_*` | `ue_asset_validation.json`（60/60）、`asset_qa_report.json`（57/57）（公开 `main`） | **VERIFIED** | 保留（已诚实限定“程序化 UI 纹理”） |
| 13 | 依托共享确定性战斗核完成 400 局 CRN 平衡仿真（Bot 胜率梯度 2%→84%），沉淀 10 起真实排错复盘（FC-001–FC-010）与 OTel 导出看板 | `phase_d5_balance_telemetry.py`、`resolver.py`、`failure_cases/FC-001..10.md` | `test_d7_08` | `designer_balance_report.json`、`otel_traces_export.json`（公开 `main`） | **VERIFIED** | 保留（已诚实写明“Bot 胜率梯度”） |
| 14 | RTX 3060 6GB 下 1600×903 PIE 短时采样稳态 59.57 FPS、峰值显存约 1 GB | UE5 PIE 审计脚本 `phase_d5_ui_audit.py` | `test_phase_d5_*` | `artifacts/phase_d5/ui_audit_report.json`（12.75s / 710 帧采样，公开 `main`） | **VERIFIED** | 保留（已诚实限定“短时采样”） |
| 15 | **全仓 398 项自动化回归通过（0 failed）** | 本地 `tests/` 58 个文件（含未提交的 11 项） | `20261225_011539_pytest_95plus_final.log` | 本地 `398 passed`；**但公开 GitHub `main` 目前仍只有 `387 passed`**！ | **UNVERIFIED_ON_PUBLIC_MAIN** | **在合入并推送 `main` 前，严禁向外界宣称 398 项**（或先使用 v2.0 简历中的 `387` 口径） |
| 16 | OpsPilot：FastAPI + LangGraph 三节点、只读白名单、四态 ToolExecutionLedger、Idempotency-Key、CAS、MCP HTTP JSON-RPC 2.0、328 SQLite 单测（14 PG 集成 + 3 在线 LLM 受控跳过） | `D:\Workspace\OpsPilot` (`c46ce52`) | `OpsPilot/README.md` | 公开仓库已对齐，已诚实标注 SQLite 与 17 项跳过 | **VERIFIED** | 保留 |

---

## 二、简历核心处置结论

1. **可直接保留的高分铁证（100% 与公开 `main` 对齐）**：条目 #2、#9、#10、#11、#12、#13、#14、#16。
2. **必须降级描述或先修代码再写**：
   - 条目 #6（`UNKNOWN` 态幂等对账）：当前存在 RT-01 重入覆写漏洞与非原子写盘，修完前不可写入简历。
   - 条目 #7（`UE 5.9 SHA-256 加载校验`、`一键回滚`）：必须明确限定为 **“纯 stdlib Release 适配器离线 SHA-256 校验”** 与 **“沙盒候选指针回滚”**。
   - 条目 #4、#7、#15（陈旧锁、统一闭环、`398` 测试）：目前仅存在于本地未提交分支，**必须先修复 P0/P1 漏洞、提交并推送到 GitHub `main`**，简历与公开仓库一致后才可对外投递 v3.0 简历。
