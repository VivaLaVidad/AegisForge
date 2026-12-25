# 2026 中国游戏 AI / Agent / 工具链岗位真实调研矩阵

> **调研说明与来源边界声明**：本矩阵为 2026 校招周期公开参考画像汇总，**未逐条采集并绑定一手招聘平台原始职位 URL 与精确职位 ID**，因此下列各公司条目均标记为 **`[待一手来源核验 / 仅作公开参考画像]`**，不得作为精确在招岗位样本引用，严禁补造未核实的 URL、职位 ID 或发布日期。

---

## 一、典型目标公司与岗位画像汇总

| 公司 / 业务群 | 代表岗位方向（2026 公开参考） | 核心职责与高频技术关键词 | 对 AegisForge 的直接命中点 | 候选人需补强/说明点 |
| :--- | :--- | :--- | :--- | :--- |
| **腾讯 IEG**（含《三角洲行动》及技术平台部） | AI 应用开发工程师（游戏研发方向）、Agentic Engineer、游戏测试开发（UE5） | Agent 基础设施与调度稳定性、LangGraph/工作流编排、UE5 AssetRegistry/Cook/Pak 工具链、CI/CD 自动化冒烟、防御式工程与容错 | Harness 隔离/锁/HITL/安全红队、UE 5.9 AssetRegistry 校验、GameBench 分层评测、SSIM 视觉回归 | 零 C++ 边界需清晰解释；强化 C++ 基础与引擎打包原理认知 |
| **网易（伏羲 / 互娱 / 雷火）** | AI Agent 工程师（游戏研发方向）、客户端工具开发、测试开发 | Multi-Agent 协作与工具调用稳定性、AI 驱动策划/程序/美术敏捷管线、UE/Unity 内部工具与性能分析、自动化测试平台 | 平衡 Agent Reflexion 闭环、400 局 CRN 数值仿真、Brain Monitor 遥测台、10 起真实 Failure Cases | 需强调“站在策划/TA 视角解决真实卡点”与统一闭环串联 |
| **米哈游 (miHoYo)** | 游戏 AI 研发工程师（Agent 方向）、工业化管线工具研发 | 工业化生产效率提升、复杂 Agent 工程落地、严格代码审查与确定性兜底 | 6+5 确定性护栏、0/24 非法逃逸、统一 Release SHA-256 契约与 Fail-Closed | 明确区隔“原型自制美术”与“工业化管线质检工具”定位 |
| **字节跳动（朝夕光年等）** | 游戏研发工具工程师、AI 研发效能、QA 测试架构/测开 | Python + 全栈工具平台、图像识别/遍历自动化测试、LLM 辅助配置生成与自动化冒烟、数据化观测 | FastAPI + Brain Monitor + Playwright 验收 + SSIM 视觉门禁 + OTel 导出 | 强调全链路 Trace、幂等与故障回滚可观测性 |
| **莉莉丝 (Lilith Games)** | 引擎/工具开发、测试开发、数据与管线开发 | 实用高效的资产检查/构建/自动化测试工具、强 Debug 与自驱力、务实不虚浮 | `run_guarded_cmd`、资产自动化校验 60/60、贴图门禁 57/57、诚实复盘文化 | 严禁夸大指标，突出“自己挖坑、复盘成 FC-001..FC-010 并固化防回归” |
| **鹰角 / 叠纸 / 完美世界** | 游戏 AI 研发、智能化管线、游戏 AI 工具链 | Python/C++、大模型 API + RAG + Agent 接入业务、引擎编辑器扩展与自动化 QA、内容与玩法理解 | 聊斋五行铸剑完整垂直切片、共享战斗核、CRN 风险校准、UE 5.9 Python 扩展 | 明确说明未在 6GB 本地卡跑重型扩散生图，而是聚焦工作流归一化与零 LLM 质检 |
| **MiniMax / 智谱等大模型厂** | Agent 应用工程师 / Agent Infra 研发 | Workflow 编排、Tool Calling、MCP、长程状态管理、确定性评测（Evaluation）与不确定性兜底 | **AegisForge Harness + OpsPilot 四态台账 / CAS / MCP JSON-RPC / Fail-Closed** 组合高度契合 | 双项目叙事可横向打通通用 Agent 应用开发岗位，扩大拿 Offer 面 |

---

## 二、2026 高频硬核能力 Top 10 需求 vs AegisForge 映射矩阵

| # | 高频岗位能力（2026 权重） | AegisForge（+ OpsPilot）现有证据 | 当前差距 | 优先级 |
| :---: | :--- | :--- | :--- | :---: |
| 1 | **真实可控的 Agent Workflow（Tool Calling / 重试 / 状态机）** | `unified_balance_loop.py` + `state_store.py`（SQLite WAL 7 表权威状态机）+ `phase14_balance_agent.py` + OpsPilot | 真实云端 LLM 在本轮可靠性收尾未付费调用（`NOT_RUN`），仅离线确定性 Provider 覆盖 | **已落地（离线验证）** |
| 2 | **不确定性兜底与防御式工程（幂等 / 锁 / 回滚 / 预算 / 崩溃恢复）** | `state_store.py`（`RT-01` UNKNOWN 不可覆写、`RT-08` 物理证据对账、`RT-03` 双桶调用前预留与 `BILLING_UNKNOWN_HELD`、`C-02` HITL 原子迁移、`C-04` 回滚三表一致）+ `isolation.py`（`RT-05` Windows 三态进程探测与所有权锁、`RT-06` `ControlledWriteGuard`） | SQLite 与文件系统间非分布式事务（依赖对账收敛）；应用级 WriteGuard 非 OS 沙盒 | **已落地（RT-01/03/04/05/06/08）** |
| 3 | **安全治理与越权拦截** | `security_guard.py` (`SEC-01..10`, `10/10`) + `ControlledWriteGuard` 路径穿越/Junction 拦截 + 零密钥外泄审计 | 限于设计测试集与应用级写入守卫 | **已落地** |
| 4 | **科学评测体系（`pass^k` / 回归集 / 反注水口径）** | GameBench v1.0（Real-LLM `pass^3=75.0%` 与 Deterministic `32/32` 拆层）+ `run_multi_policy_crn_eval()`（复用真实 8 策略 `phase14_eight_bot_benchmark.py` 与 `CRN_REGRESSION_BLOCKED` 负向控制） | 真实云端 LLM 历史评测非本轮重跑 | **已落地（RT-07）** |
| 5 | **UE5 编辑器工具链与资产自动化（AssetRegistry / Python）** | `verify_ue5_release_runtime.py`（真实 `UnrealEditor-Cmd.exe` UE 5.9.0 Layer C 候选 Release 加载 `PASS`）+ `ue_asset_validator.py`（`60/60`）+ `runtime_release_adapter.py` | Layer D/E/F 本轮 `NOT_RUN`；零 C++ 边界需诚实说明 | **Layer A–C 已实测** |
| 6 | **游戏自动化 QA（视觉回归 / 数值仿真 / 烟雾验证）** | 400 局真实内核 CRN + 12/12 合成故障 SSIM 门禁 + Playwright 看板验收 | 外部真人试玩为 0（`NOT_VERIFIED`）；SSIM 尚未覆盖动态粒子大变动场景 | **P2（保留透明边界）** |
| 7 | **MCP 协议与跨系统集成** | AegisForge UE5 MCP 治理 + OpsPilot HTTP JSON-RPC 2.0 MCP 实现 | CI 侧 UE5 MCP 为 `MockUE5Adapter`，实机走 `PythonScriptPlugin` | **已具备（需准确表述）** |
| 8 | **AIGC 管线工程化（规范化 / 质检 / 版权合规）** | ComfyUI JSON 归一化脚本 + 57/57 零 LLM 白边/色域质检 + `ASSET_COPYRIGHT_COMPLIANCE.md` | 非真实本地高显存扩散训练/生图；定位为“资产 QA 与合规门禁工具” | **已具备（需防夸大）** |
| 9 | **可观测性（Trace / 看板 / 故障复盘文化）** | Brain Monitor 6 视图 + OTel/Langfuse JSON 导出 + `FC-001..FC-010` | 需为统一闭环补充单一结构化 Run Trace 输出（含成本、CRN 前后对比、HITL 审计与 Release SHA-256） | **P1（本轮解决）** |
| 10 | **工程规范与计算机基础（Python / SQL / 并发 / Git）** | 387 + 328 项测试、原子写入、SHA-256 不可变快照、CAS 乐观锁 | 面试需准备 Python 底层、SQL 事务/锁与 C++ 基础问答 | **长期面试准备** |

---

## 三、岗位投递优先级结论

- **Tier 1 主申岗位（命中度最高，建议主简历直接投递）**：
  1. **AI Agent 游戏研发工程师 / 游戏 AI 应用开发工程师**（腾讯 IEG、网易伏羲/互娱、米哈游、字节、鹰角）
  2. **游戏研发工具链 / AI 研效工程师（UE5 / Python）**（腾讯、网易、莉莉丝、字节、完美世界）
  3. **游戏 AI 测试开发 / 自动化 QA 工程师**（腾讯 IEG、网易、莉莉丝、字节）
- **Tier 2 强关联扩展岗位（结合 OpsPilot 双项目投递）**：
  4. **AI Agent 应用工程师 / 大模型应用后端工程师**（MiniMax、智谱、字节、阿里、腾讯混元及垂直 AI 团队）
- **暂不优先硬投**：纯底层 C++ 渲染引擎研发、纯多模态大模型预训练算法岗（与本科工程落地型画像不匹配）。
