# PHASE2_MILESTONE_ROADMAP — Phase 2 分阶段实施路线图、依赖与工作量估算

> **实施纪律**：按单主线渐进推进，严禁同时启动多个大型子系统；每个里程碑均带硬性退出门禁与人工审批节点；当前规划严格只读，**获批前绝不开始 M1 编码**。

---

## 一、推荐实施顺序与里程碑总表

| 里程碑 | 名称 | 核心交付物 | 前置依赖 | 预计工作量与估算依据 | 退出验收产物 |
|---|---|---|---|---|---|
| **M1** | **单一真源、实体 Schema 与配对 CRN 引擎升级** | `GAME_ENTITY_DATA_MODEL` Pydantic 模型；统一 `card_catalog.json` / `liaozhai_bestiary.json` / `liaozhai_events.json` 读取器（消除 `balance_auditor.py` 双源漂移）；分流派配对 CRN 仿真器（输出 $\Delta$/SE/95% CI）；`data/releases/` 版本快照与指针结构 | Phase 1.5（已完成） | **2.5–3 天**（战斗核 `resolver.py` 与 `liaozhai_systems.py` 已存在，主要是 Schema 建模 + 仿真统计重构 + 单元测试） | `pytest` 100% 绿；产出当前 0–5 劫基线三流派 CRN 统计基线报告（JSON） |
| **M2** | **九支柱 GDD Schema、7 维确定性质量门禁与渲染器** | `GDDDocumentSpec`（A–I 九支柱）Pydantic 模型；7 维确定性质量门禁引擎（含 `CONS_002` 文案-数值漂移检测 + 4 层防永动机）；确定性 `GDD.md` 渲染器；影响面拓扑分析器 | M1 | **2.5–3 天**（纯确定性 Python 规则引擎 + 黄金正反例单测） | 合法基线 GDD 0 Blocker 通过；注入 7 类缺陷 100% 阻断；渲染出可直接交付团队的 `GDD.md` |
| **M3** | **单供应商 Structured LLM Provider 与真实 Token 记账** | 重构 `copilot/provider.py` 为 `StructuredLLMProvider`（1 个 OpenAI 兼容真实模型供应商 + Pydantic Structured Output + 超时/重试 + 自动降级 `DeterministicStubProvider`）；持久化真实 `token_usage`（`model`/`prompt_tokens`/`completion_tokens`/`latency_ms`/`estimated_cost_usd`） | M2 | **2 天**（仅接 1 家供应商，不做多模型路由或 Multi-Agent） | 离线 Stub 测试全绿 + 小样本真实调用产出带真实 `token_usage` 与延迟的 Trace JSON（如暂不配置 Key 则清晰标注 `MOCK_ONLY`） |
| **M4** | **Game Design Copilot 两阶段审批工作流与受控发布/回滚** | 拆分 `copilot/workflows/game_design_workflow.py`（10 步双 `interrupt()` 工作流）；注册 6 个受控工具（L0/L1/L2/L3/L4）；实装 `design.stage_release_candidate`、`design.publish_approved_release`（绑定 `bundle_sha256`）与 `design.rollback_release` | M1 + M2 + M3 | **3 天**（直接复用 Phase 1.5 已通过验证的 `CopilotOrchestrator` 多中断点 + `TX-Reserve`） | 端到端跑通 BM-1..BM-5（含两阶段审批、篡改拦截、`O(1)` 原子回滚）并导出完整 Trace JSON |
| **M5** | **UE 5.9 纵向切片实机对接与自动化验收** | 最小改造 `rift_table_game.py` 路径加载器（支持相对 `_REPO_ROOT` 与只读消费 `data/releases/active_release.json`，保持原文件兼容回退）；补齐只读 UE 资产检查与 PIE 冒烟脚本；执行 Vertical Slice v1 实机试玩、日志与截图验收 | M4 + 人工明确批准触碰 `ue5_rift_echoes/` 路径 | **2–3 天**（仅在获批后微调加载入口，不动核心战斗公式与 3D 场景架构） | UE 5.9 实机加载 `release_id` 玩通新卡与重平衡波次；产出实机日志、截图与回滚实测证据 |

**总预计工期**：约 **12–14 个工作日**（分 5 个可独立验收的小里程碑，每步均可随时停机审计）。

---

## 二、模块依赖关系图

```mermaid
flowchart TD
    P15["Phase 1.5 加固底座\n(Orchestrator / TX-Reserve / SQL CAS / canonical.py)"]
    M1["M1: 实体 Schema + 单一真源 + 配对 CRN (95% CI)"]
    M2["M2: 9支柱 GDD Schema + 7维确定性质量门禁"]
    M3["M3: 单 Provider Structured LLM + Token 记账"]
    M4["M4: 双中断点 Game Design Workflow + L4 发布/回滚"]
    M5["M5: UE 5.9 只读加载器对接 + PIE Vertical Slice 验收"]

    P15 --> M1
    M1 --> M2
    P15 --> M3
    M2 --> M3
    M1 --> M4
    M2 --> M4
    M3 --> M4
    M4 --> M5
```

---

## 三、明确延后至 Phase 3+ 的非核心事项（防范围蔓延）

- ❌ 多模型路由 / 多 Agent 自由对话群（无 Benchmark 证明收益前绝不引入）；
- ❌ ComfyUI 本地部署与自动化生图管线（等纵向切片跑通且有明确 TA/AIGC 需求后再议）；
- ❌ UE 5.9 原生二进制 `UDataTable` `.uasset` 自动覆盖导入（Phase 2 先用可 Diff/可回滚的 JSON + Manifest 契约）；
- ❌ PostgreSQL + Redis 分布式多 Worker 部署（本地开发验证阶段保持单机 SQLite，维持清晰存储边界即可）。
