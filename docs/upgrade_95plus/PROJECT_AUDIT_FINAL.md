# AegisForge 独立技术审计总报告（Upgrade Pre-Flight Baseline）

> **审计角色**：AI Agent 系统架构师 / 游戏 AI 研发工程师 / UE5 工具链工程师 / 高级软件工程审查员 / 技术招聘评审官  
> **审计时间**：2026-12-25（只读基线核验）  
> **审计范围**：`D:\Workspace\AegisForge`（主项目）、`D:\Workspace\OpsPilot`（辅证项目）、`D:\Workspace\Resume_v2_Audit_Package\`（当前最新简历基准）

---

## 一、仓库与保护基线核验结果（只读实测）

| 核验项 | 实测结果 | 状态 |
| :--- | :--- | :---: |
| AegisForge 本地分支 | `feature/phase15-product-quality` | VERIFIED |
| AegisForge 本地 `HEAD` | `8e0e0442e28725773ae5ec563b5f4191e8b22caf`（与远端 `origin/main` 一致） | VERIFIED |
| 历史里程碑标签 | `v1.0.0-portfolio` (`cc6cb91`)、`visual-baseline-approved` (`4782362`)、`baseline-2026-12-14` | VERIFIED |
| 历史视觉保护分支 | `backup/phase13-visual-baseline-d81a44a` (`d81a44a027b05459450638fa2aaefc9dd4e4576a`) | VERIFIED |
| AegisForge 工作区状态 | `git status --short` 为空（干净，0 未提交改动） | VERIFIED |
| 默认官方 Release 指针 | `data/releases/active_release.json` → `rel_m1_copy_aligned_v1`（`manifest_sha256=8f58cb6b...`） | LOCKED |
| `L_LanruoCourtyard_VS.umap` SHA-256 | `576E57E18CCE6BA05672DBB6A31BAA669BC9883092ABFADB48B057BC8905760E` | LOCKED |
| `L_RiftTable_Main.umap` SHA-256 | `8A9F9EB12F493A6E77401829DAD716BDDF74C67FC8D321773CD9DE5AA7FFDF4F` | LOCKED |
| OpsPilot 本地状态 | 分支 `main`，`HEAD = c46ce52`，工作区干净（`328 passed / 17 controlled-skipped`） | VERIFIED |
| OmniEdge 本地核查 | `D:\Workspace` 中不存在 `OmniEdge` 目录；不可在简历或文档中编造其细节 | NOT_FOUND_LOCALLY |

---

## 二、技术栈真实落盘现状审查

| 声明技术 | 当前代码真实状态 | 关键文件位置 | 结论 |
| :--- | :--- | :--- | :--- |
| Python 3.12 / FastAPI | 生产可用，支撑 Brain Monitor 后端与遥测 API | `apps/forge_backend/main.py` | **真实在用** |
| LangGraph (`StateGraph` / `AsyncSqliteSaver` / `interrupt`) | 真实编译并有测试，但默认生成器为 `DeterministicSelfHealingGenerator` | `apps/forge_backend/agents/config_gen_graph.py:1-100` | **框架在用 / 默认非真 LLM** |
| OpenAI-compatible 真实云端 LLM (`qwen3.7-plus`) | 真实 `httpx` 调用、Reflexion 3 轮自愈、Trace JSONL 落盘 | `apps/forge_backend/agents/phase14_balance_agent.py:525-880` | **真实在用（离线批量）** |
| 确定性 Agent Harness | `FileLockGuard` / `ReadBeforeWriteSnapshot` / `WorktreeTransaction` / `HITLGateController` / `ThreeTierModelRouter` / `SecurityGuard` | `apps/forge_harness/*.py` | **已实现但尚未贯穿主闭环** |
| UE 5.9 + PythonScriptPlugin (Py 3.13) | 真实编辑器内运行 `rift_table_game.py`、AssetRegistry 扫描与 PIE 渲染 | `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/` | **真实在用（UncookedOnly 限制）** |
| MCP (`ModelContextProtocol`) | 后端具备工具注册表与 `MockUE5Adapter` + Live HTTP；Shipping 打包已设硬拦截 | `apps/forge_backend/mcp/ue5_adapter.py`, `security_guard.py:16-17` | **编辑器联调 + CI Mock** |
| Pydantic v2 & SQLAlchemy 2 | 强校验 canonical schema (`CanonicalGameDataBundle`) 与数据表模型 | `apps/forge_backend/game_data/schemas/entities.py` | **真实在用** |
| CRN 确定性仿真 + 共享战斗核 | 400 局 8 策略共享种子直调真实 `resolver.py` + `sword_forge.py` | `scripts/phase_d5_balance_telemetry.py:1-180` | **真实在用** |
| Playwright / SSIM QA / OTel | 无头 Chromium 看板验收、纯 NumPy/Pillow SSIM 视觉回归、Langfuse 兼容 JSON 导出 | `scripts/verify_monitor_playwright.py`, `visual_regression_gate.py` | **真实在用** |
| ComfyUI / 扩散生图 | 仅含 2 份 Git 归一化 JSON 工作流模板与云端配置；57 张 UI 贴图为 Pillow/NumPy 程序化烘焙 | `pipelines/comfy_workflows/`, `scripts/generate_d4_studio_ui_atlas.py` | **模板归一化 + 程序化烘焙** |

---

## 三、升级前独立基线评分（严格按证据，不虚高）

### 3.1 AegisForge 项目基线评分（升级前）

| 评价维度 | 权重 | 升级前得分 | 核心得分/扣分依据 |
| :--- | :---: | :---: | :--- |
| Agent 架构与真实性 | 15 | **12.0** | 有真实云端 `qwen3.7-plus` Reflexion + Trace（`pass^3=75.0%`），但 `apps/forge_harness/` 尚未作为统一执行主干接入 `phase14_balance_agent` + `ContentReleaseManager` + UE5 加载校验 |
| Harness 与安全治理 | 15 | **12.5** | Worktree/Lock/HITL/Budget/10 项安全拦截均已代码化并通过单测，但 `FileLockGuard` 缺 `SIGKILL` 陈旧锁 TTL 恢复、`HITLGateController` 缺审批后崩溃 `UNKNOWN` 对账态 |
| 游戏研发业务价值 | 15 | **13.5** | 直击数值平衡（400 局 CRN + 6+5 护栏）、UE 资产校验（60/60）、贴图白边/色域 QA（57/57）与视觉回归（12/12）等真实研发痛点 |
| UE5 运行时与闭环落地 | 15 | **13.0** | `runtime_release_adapter.py`（1104 行纯 stdlib SHA-256 校验）与 UE 5.9 PIE 16:9 实机及录屏已验证，但受零 C++ `UncookedOnly` 限制无法独立 Shipping `.exe` |
| 评测体系与可信度 | 15 | **12.5** | Real-LLM 与 Deterministic 已拆层，有 `pass^3`、Wilson CI 与 10 起真实 `failure_cases/`；但 `gamebench_v1_report.json` 中 `01_task_success_rate.value=1.0` 仍略易引发歧义，且成本降幅 `89.9%` 为模拟值 |
| 工程质量与可复现性 | 10 | **8.8** | 387 tests 0 failed、`.umap` 哈希锁定、无密钥泄漏、文档同步较好；但端到端闭环脚本分散在多个历史 Phase 模块中 |
| 游戏成品观感与体验 | 10 | **7.2** | 16:9 宋代水墨 UI、剑胚四相与 10 层堪舆图已实机可玩并有 MP4 演示，但 `HUMAN_PLAYTESTED = NOT_VERIFIED`（0 外部真人试玩，4 份为 Synthetic），视觉仍属独游原型 |
| 展示与简历可验证性 | 5 | **4.5** | GitHub 已公开完整源码、两份压缩 MP4 实机演示、Brain Monitor 验收截图与合规审计表 |
| **升级前项目总分** | **100** | **84.0 / 100** | **已达强应届生精选作品集水平，但距 90–95+ 差一条真正串联 Harness + Balance Agent + CRN + HITL + Candidate Release + Rollback + 故障恢复的统一端到端主闭环** |

### 3.2 当前最新简历（v2.0 `04_RESUME_FINAL_MAIN.pdf`）基线评分

| 维度 | 权重 | 升级前得分 | 核心依据 |
| :--- | :---: | :---: | :--- |
| 求职定位清晰度 | 15 | **13.5** | 岗位定位聚焦游戏 AI Agent / 工具链 / AI 测开，2–3 行简介凝练 |
| 项目证据真实性 | 20 | **18.0** | v2.0 已清除 v1.0 的占位符与夸大词，明确标注 100 步模拟与 17 项受控跳过 |
| 技术表达深度 | 20 | **16.5** | 已有 Harness、CRN、UE5 工具链与 OpsPilot 叙事，但缺少统一闭环事务与崩溃对账的端到端串联证明 |
| 数据口径一致性 | 15 | **13.5** | 与 `03_METRICS_RECONCILIATION.md` 基本一致 |
| 版面与信息密度 | 15 | **13.5** | 单页 A4、`9.5pt`、右上角嵌入证件照、含可点击 GitHub Demo 链接 |
| 面试抗追问能力 | 15 | **12.5** | 若面试官追问“Harness 是真的管住平衡 Agent 写入与发布了，还是单独演示脚本？”，升级前必须诚实承认尚未全链路贯通 |
| **升级前简历总分** | **100** | **87.5 / 100** | **诚信度与版面已良好，但底层工程闭环补强后可显著拉高技术抗拷打上限** |

---

## 四、本轮升级的核心诊断结论（决定 Stage E 唯一发力点）

**不要再堆叠第 11 个新 Agent 或新玩法。** 当前阻碍 AegisForge 迈入 90–95+ 第一梯队的最大结构性短板有且仅有三项：
1. **控制平面与主业务 Agent 割裂**：`apps/forge_harness/`（锁、Worktree、HITL、三级路由预算、安全护栏）与 `phase14_balance_agent.py` + `ContentReleaseManager` + `runtime_release_adapter.py` + 真实内核 CRN 仿真尚未合并为**一条统一的、可 CLI 一键执行、可落盘单一 Trace、且被完整故障注入测试覆盖的端到端生产闭环**。
2. **故障恢复边界尚有两处硬缺口**：`FileLockGuard` 在进程被 `SIGKILL` 强杀后缺少陈旧锁（Stale PID + TTL）自动恢复机制；`HITLGateController` 缺少审批通过后执行中途崩溃的 `UNKNOWN_PENDING_RECONCILIATION` 状态与幂等对账流。
3. **永久性诚实边界必须结构化定性**：UE 5.9 零 C++ 无法打 Shipping `.exe`、0 外部真人试玩（`NOT_VERIFIED`）、`89.9%` 路由降本为模拟值、`57` 张 UI 贴图为程序化烘焙——这些必须在真相源、简历与 20 题面试防御手册中保持 100% 透明一致。
