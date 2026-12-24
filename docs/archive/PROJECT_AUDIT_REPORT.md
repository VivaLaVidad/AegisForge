# AegisForge 项目全景技术与进度审计报告（只读审计）

- **审计对象**：`AegisForge`（含《聊斋志异·五行铸剑》主线、《夜巡司》第二游戏线与 Copilot 工程底座）
- **审计模式**：严格只读，所有结论均基于仓库源码、配置、测试与 Git 提交记录
- **当前分支与基线**：`feature/phase15-product-quality`（`bfdd805`），视觉基线标签 `visual-baseline-approved`（`d81a44a`），`HUMAN_PLAYTESTED = NOT_VERIFIED`

---

## 0. 仓库结构与技术栈清单

### 0.1 核心目录树（过滤构建/缓存目录）
```text
AegisForge/
├── apps/
│   ├── forge_backend/          # FastAPI 后端、LangGraph、Copilot、RAG、MCP、Voice、Agent
│   │   ├── agents/             # 16 个 Agent/管线模块（config_gen_graph, phase14/15 等）
│   │   ├── api/                # copilot_routes.py
│   │   ├── copilot/            # orchestrator, policy, approvals, state_machine, trace, tools
│   │   ├── game_data/          # M1 Canonical 数据基座、ReleaseManager、8-Bot CRN 仿真
│   │   ├── mcp/                # registry.py, server.py, ue5_adapter.py
│   │   ├── memory/             # run_memory_store.py, tavern_a2a_bus.py, trait_engine.py
│   │   ├── rag/                # bm25_sparse, chunker, hybrid_retriever, onnx_embedder, reranker
│   │   ├── services/           # llm_pact_provider, governance, chaos_fallback, aigc_sprite_pipeline
│   │   └── voice_asr_vad/      # dual_track_cpu_voice.py, fast_interrupt.py
│   ├── forge_web/              # index.html, studio.html
│   ├── liaozhai_combat_kernel/ # 共享纯 Python 战斗内核 (resolver.py, 321 行)
│   └── roguelike_sim_core/     # 早期铜炉 CRN/MonteCarlo 仿真内核
├── data/                       # canonical/, releases/ (snapshots + channels), aegisforge_dev.db
├── docs/ & docs_research/      # Phase 1/1.5 独立审计报告与架构研究
├── eval_benchmarks/            # RAG 15 题消融评测 (run_rag_ablation.py)
├── scripts/                    # 启动、UE5 无头验证、语音模型下载脚本
├── tests/                      # 45 个 pytest 测试文件
└── ue5_rift_echoes/            # UE 5.9 零编译工程 (RiftEchoes.uproject)
    ├── Plugins/AegisForgeTools/Content/Python/aegis_tools/rift_table_game.py (6314 行)
    ├── RawAssets/              # Audio, Fonts, Phase13_FoxSpirit, TabletopArt 等
    └── Tools/                  # 30 个 UE5 导入/PIE 验收/视觉回归门禁脚本
```

### 0.2 完整技术栈
- **游戏引擎**：Unreal Engine `5.9`（`RiftEchoes.uproject`，零 C++ 编译器模式，启用 `PythonScriptPlugin`、`ModelContextProtocol`、`RemoteControl`、`StateTree`、`GameplayStateTree`、`GeometryScripting`、`AegisForgeTools`）。
- **后端与 Agent 框架**：Python `>=3.11`（实测 `3.12.7` / UE 内嵌 `3.13`）、`FastAPI`、`Uvicorn`、`Pydantic v2`、`SQLAlchemy 2.0` + `aiosqlite`、`LangGraph >=1.0` + `langgraph-checkpoint-sqlite`、`httpx`、`numpy`、`onnxruntime`、`Pillow`、`jieba`。
- **LLM / 语音 / 多模态模型**：
  - **LLM（`apps/forge_backend/services/llm_pact_provider.py`）**：支持 3 种零改码切换模式——`local`（默认离线确定性编译）、`ollama`（本地 `http://127.0.0.1:11434`，默认 `qwen3:4b`）、`openai_compatible`（DeepSeek/OpenAI/Gemini 兼容接口，密钥通过环境变量注入，报告中 `<REDACTED>`）。
  - **语音（`apps/forge_backend/voice_asr_vad/dual_track_cpu_voice.py`）**：零显存 CPU 双轨设计，规划/适配 `sherpa-onnx` KWS (`sherpa-onnx-kws-zipformer-zh-en-3M`) + `TEN VAD / Silero VAD` + `SenseVoice-Small INT8`。
  - **多模态/AIGC 美术**：Phase 11–13 资产通过外部图像生成（Nano Banana）+ 本地 Pillow/Alpha 抠图管线导入 UE5。
- **数据库与检索**：SQLite（`data/aegisforge_dev.db` + LangGraph Checkpoint SQLite）、BM25 + ONNX/Hash Dense + RRF 混合检索（`apps/forge_backend/rag/`）。
- **编辑器自动化与 MCP**：`ue5_rift_echoes/.mcp.json` 配置 `unreal-mcp-ue59`（HTTP `127.0.0.1:8000/mcp`）与 `aegisforge-governance-mcp`（stdio `python -m apps.forge_backend.mcp.server`），辅以 UE5 Remote Control（`:30010`）。

---

## 1. 制作过程与迭代演进（基于 Git 历史与文档）

- **Phase 0–1.5（`feat/phase0-foundation` → `feat/phase1-copilot-orchestrator` → `feat/phase1.5-hardening`）**：搭建 FastAPI + LangGraph Copilot 编排底座、L0–L4 权限审批、幂等与崩溃恢复加固，并抽离 `apps/liaozhai_combat_kernel/resolver.py`。
- **Phase 2 M1–M2（`feat/phase2-m1-*` → `feat/phase2-m2-*`）**：建立 `CanonicalGameDataLoader`、`ContentReleaseManager`（不可变快照 + SHA-256 校验）与 UE 5.9 `runtime_release_adapter.py`。
- **Phase 3–4D（`feat/phase3-playable-vertical-slice`）**：游戏本体从早期铜炉 5×7 战棋转向《聊斋志异·五行铸剑》卡牌 Roguelike，补齐 T0–T5 教程、10 层地图、商店/奇遇/篝火与 `rel_p4c_mirror_demon_v1`。
- **Phase 5–8**：扩展第二款游戏《夜巡司》（`nightwatch`）验证跨游戏管线，但暴露出 3D 低模人偶与聊斋志怪审美脱节的问题。
- **Phase 9–13（`d81a44a`）**：美术方向重置为宋代工笔水墨 + HD-2.5D 舞台（`T_BG_DeepMountainMist_P11`、`荒祠狐魅` 16 帧图集与独立音频），冻结 `visual-baseline-approved` 标签。
- **Phase 14–15（`7665256` → `dd8f4c8` → `bfdd805`）**：建立 143 项视觉防火墙，修复 `rel_m1` 随机出牌 `100%` 通关的数值失衡（8 策略 360 局配对 CRN 技能梯度从 `0%` 提升至 `+93.3%`），落地 Game Balance / QA / Content Agent 与 Boss 三段式循环。
- **核心痛点模块**：`rift_table_game.py` 膨胀至 **6,314 行**单体文件；UE 5.9 GUI PIE 自动化受显存与编辑器退出稳定性影响偶发超时；真人试玩尚未系统开展。

---

## 2. 游戏核心设计、玩法循环与 AI 原生价值

- **游戏定位**：东方志怪题材（《聊斋志异》）、宋代工笔水墨风格、2.5D 俯视/斜侧战斗舞台、五行相生相克卡牌 Roguelike。
- **单局核心循环**：选流派（剑修/符师/鬼道）→ 10 层秘境地图推进（普通战斗 / 精英 / 奇遇 / 商店 / 篝火 / 第 10 层黑山老妖 Boss）→ 出牌触发五行相生（`×1.65` + 副作用）与相克（碎盾）→ 战后选牌/海克斯/锻剑成长。
- **AI 原生 vs 传统确定性**：
  - **严格确定性（不交由 LLM 实时决定）**：战斗伤害/护盾/五行反应（`resolver.py`）、Boss 循环（`rift_table_game.py`）、奇遇/商店经济结算。
  - **AI Agent 赋能环节**：局外 **AI Balance Agent**（诊断 8-Bot 遥测 → 生成 12 字段补丁 → 确定性校验 → 候选 Release）、**Game QA Agent**、**Game Content Agent**，以及局内可选的 **Pact Forge 言灵造牌**（`PluggablePactLLMProvider`）。

---

## 3. 系统总架构与引擎-AI 通信协议

```text
[UE 5.9 RiftEchoes (Python 3.13)]          [FastAPI / Agent Backend (Python 3.12)]
  ├─ RiftTableRuntime (6314行)  <--Release-->  ContentReleaseManager (data/releases/)
  ├─ runtime_release_adapter.py               ├─ CopilotOrchestrator + PolicyEngine
  ├─ phase13_liaozhai_25d_stage               ├─ PluggablePactLLMProvider (local/ollama/openai)
  └─ .mcp.json (:8000/mcp, stdio) <---------> └─ UE5MCPToolRegistry / RemoteControl (:30010)
```

- **快慢系统解耦**：UE 5.9 战斗主循环（`tick(dt)`、卡牌飞行、HitStop、2.5D 动画状态机）完全在本地确定性运行，**零阻塞等待 LLM**；AI 平衡与内容生成均在局外异步完成并封版为不可变 Release，由引擎启动时通过 `AEGISFORGE_RELEASE_CHANNEL` 原子加载。

---

## 4. Agent 大脑、记忆与确定性护栏

- **决策与编排**：
  - `CopilotOrchestrator`（`apps/forge_backend/copilot/orchestrator.py`）：任务生命周期状态机 + L0–L4 权限分级 + 人工审批门禁。
  - `BalancePatchValidator`（`apps/forge_backend/agents/phase14_balance_agent.py`）：对 AI 平衡补丁执行 6 类确定性拒绝门禁（缺证据、幻觉字段、越界、0 费死循环、单步削弱 >45% 致残流派、仅改仿真器）。
  - `PactForgeCompiler`（`apps/forge_backend/agents/pact_forge_dsl.py`）：将 LLM 输出约束为 18 原语 `PactRelicDSL` Pydantic Schema，并强制经过防死循环校验与 100 局 CRN 仿真。
- **记忆与上下文**：`apps/forge_backend/rag/hybrid_retriever.py`（Dense + BM25 + RRF）与 `apps/forge_backend/memory/run_memory_store.py`。
- **兜底策略（Fallback）**：LLM 超时或关闭时自动回退 `local_deterministic`；Release 校验失败时 Fail-Closed 拒绝加载并保留上一可用指针。

---

## 5. 多模态链路、AIGC 资产管线与硬件性能约束

- **硬件基线**：`Ryzen 7 6800H` + `RTX 3060 Laptop 6GB`（VRAM 紧张，因此语音管线设计为 0 MiB VRAM 的 CPU 双轨方案 `dual_track_cpu_voice.py`）。
- **AIGC 资产管线**：`phase14_visual_regression_gate.py` 对 143 项已批准美术/音频/材质资产执行 SHA-256 锁定，防止重复生成或画质回退；`phase15_content_agent.py` 维护资产溯源台账。
- **性能瓶颈**：UE 5.9 编辑器与多实例 PIE 共享 6GB 显存时易出现启动慢或超时（Phase 15 PIE `PID=2208` 在 115s 内超时）；`rift_table_game.py` 单体过大增加维护与热重载成本。

---

## 6. 可观测性、调试工具与量化评测（Observability & Eval）

- **可观测性**：`apps/forge_backend/copilot/trace.py`（SQLite Trace 账本）、`data/releases/release_audit.jsonl`（Release 切换审计流）、UE5 控制台日志与 `phase14_p1_ue5_pie_evidence.json` 实机证据。
- **量化评测体系**：
  - `eval_benchmarks/run_rag_ablation.py`：RAG 15 题消融评测。
  - `apps/forge_backend/game_data/balance/phase14_eight_bot_benchmark.py`：8 策略配对 CRN 仿真基准（已跑通 360+120 局，含 Wilson 95% CI 与 5 五行专精分布）。
  - `apps/forge_backend/agents/phase15_qa_agent.py`：截图分辨率/亮度/视觉防火墙自动化 QA。

---

## 7. 当前真实开发进度与技术债清单

| 模块名称 | 核心路径 | 当前状态 | 已知缺陷或阻塞点 |
| :--- | :--- | :---: | :--- |
| 共享战斗内核 | `apps/liaozhai_combat_kernel/resolver.py` | `[已跑通]` | 无，确定性单源真相 |
| 聊斋卡牌游戏运行时 | `.../aegis_tools/rift_table_game.py` | `[已跑通]` | 6,314 行单体过大，急需按 UI/战斗/地图拆包 |
| Release 与内容管线 | `apps/forge_backend/game_data/release/` | `[已跑通]` | 需人工试玩后决定是否晋升默认 Release |
| 8-Bot CRN 平衡基准 | `.../balance/phase14_eight_bot_benchmark.py` | `[已跑通]` | 五行专精每系仅 9 局，需扩大样本量 |
| AI Balance / QA / Content Agent | `apps/forge_backend/agents/phase14_balance_agent.py`, `phase15_*.py` | `[已跑通]` | Phase 15 PIE 超时导致 QA Agent 本轮报 `False` |
| Copilot 编排与审批底座 | `apps/forge_backend/copilot/` | `[部分实现/半成品]` | 尚未接入真实付费云端 LLM API |
| 零显存 CPU 双轨语音 | `apps/forge_backend/voice_asr_vad/dual_track_cpu_voice.py` | `[部分实现/半成品]` | 依赖本地 ONNX 模型下载，未接入实机主循环 |
| 真人试玩验收 | `PHASE15_ACCEPTANCE_AND_LIMITATIONS.md` | `[仅规划/TODO]` | `HUMAN_PLAYTESTED = NOT_VERIFIED` |

**90 秒无剪辑实机 Demo 缺口**：1) 确保 6GB 显存独占以稳定启动 UE 5.9 PIE（避免超时）；2) 走通“第 1 层战斗 → 奇遇血契 → 商店精炼 → 黑山老妖 P1/P2”连续录制并补齐剪辑衔接。

---

## 8. 工程规范与开源展示就绪度

- **优势**：45 个 `pytest` 测试文件、完整的 M1/M2/Phase 14/15 审计与证据归档、严格的 `ReleaseManager` 不可变快照与视觉防火墙，非常适合向面试官展示 **AI Agent 工程护栏与可审计闭环**。
- **短板**：`README.md` 仍停留在早期 V3.0 铜炉 5×7 描述，与当前《聊斋志异·五行铸剑》主线不一致；`rift_table_game.py` 6,314 行单体文件可读性偏低；根目录积累了较多阶段性 `.md` 报告，建议对外展示前归档至 `docs/archive/` 并更新 `README.md`。
