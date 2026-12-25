# AegisForge Phase 4A — 工程与架构技术债务审计报告 (`TECHNICAL_DEBT_REPORT.md`)

> **原则**：不因单体文件大而盲目推倒重写；识别真实阻塞 Phase 4B–4F 的结构性债务，制定可回滚的渐进式解耦方案。

---

## 一、核心技术债清单（按架构影响分级）

| 编号 | 模块 / 文件 | 债务描述 | 实证依据 | 对 Phase 4 的直接阻塞影响 | 渐进式治理策略 |
|---|---|---|---|---|---|
| **TD-01** | `rift_table_game.py` (`4,633` 行) | **巨型单体 God Object**：状态机、战斗规则、12 套局内子系统、3D 动画、输入分发、HTTP 调用、1,000 行 Canvas HUD 全部塞在单一类 `RiftTableRuntime` 与 `RiftTableHUD` 中 | `L342–3619` (`RiftTableRuntime` 3,278 行) + `L3642–4611` (`RiftTableHUD` 970 行) | 新增渐进教程遮罩、多行为敌人 AI、Boss 阶段、多状态音频与新 UI 层级极易引入回归 Bug 且难以单测 | **不重写全文件**；按边界渐进拆出 4 个纯 Python 协作者模块：`tutorial_controller.py`、`enemy_ai_patterns.py`、`audio_director.py`、`hud_layout.py`，由 `RiftTableRuntime` 委托调用 |
| **TD-02** | `balance_auditor.py` & `crn_simulator.py` | **仿真器与真实游戏规则脱节 + 单策略盲区**：仅含 1 种贪心 Bot，且漏模拟遗物/海克斯/换牌/升级/敌人独特行为 | `balance_auditor.py:46–120` 仅模拟基础出牌；缺少随机/攻/防/元素/省费/规则感知 6 策略对比 | 导致“仿真 52% 胜率 vs 真人随便点 1 回合清场”的严重误判 | 在 `apps/forge_backend/game_data/balance/` 下扩展 **Multi-Policy Eval Harness（6 策略 Bot）**，直接复用统一战斗规则与真实状态机（不改受保护 `resolver.py`，通过配置驱动） |
| **TD-03** | `apps/forge_backend/copilot/provider.py` (`49` 行) & `level_authoring.py` | **无真实 LLM Provider 集成**：当前仅确定性规则模板与 Stub Provider，`token_usage` 恒为 `null` | `provider.py` 仅 49 行 Stub；`plan_level_from_brief()` 为硬编码字典模板 | 无法证明“真实概率性 LLM → 确定性校验 → 审批 → UE5 运行”的企业级闭环 | 在 Phase 4E 实现 `StructuredLLMProvider`（支持 OpenAI-Compatible / Gemini / DeepSeek 环境变量配置 + Strict JSON Schema + 超时/重试/降级 Stub + 真实 Token/延迟/成本账本） |
| **TD-04** | `card_art_renderer.py` & `T_CARD_*.uasset` | **卡牌文字烘焙进 PNG 纹理**：卡牌数值/文案一改，UE 贴图即刻过时（当前仍显示旧版 `×2`） | `03_pie_wave1_combat.png` 牌面文字 `×2` 与检查器 `×1.65` 不一致 | Phase 4B 数值重构与 Phase 4E LLM 动态生成新卡后，烘焙卡面必将大面积文案错乱 | 卡面贴图改为 **纯插画 + 元素边框**（无烘焙数值文本），卡牌费用/名称/攻防数值/描述全部由 `RiftTableHUD` 从当前 M1/M2 Release JSON 实时渲染 |
| **TD-05** | `rift_table_game.py` & `apps/forge_backend/copilot/` | **游戏业务逻辑与通用 Agent 底座未解耦**：`CopilotOrchestrator` 已通用化，但 `copilot/tools.py`、`game_data/schemas/entities.py`、`level_authoring.py` 直接绑定《五行铸剑》五行字段 | `entities.py` 与 `level_authoring.py` 直接硬编码 `WOOD/FIRE/EARTH/METAL/WATER` 与 `L_LanruoCourtyard_VS` | 不满足跨游戏复用要求（未来接入 RPG/经营模拟需修改核心编排） | Phase 4F 抽出 `GameAdapter`（`LiaozhaiRoguelikeAdapter` + 第二个品类最小 Adapter）与 `EngineAdapter` 接口，保持 `CopilotOrchestrator` 零游戏硬编码 |
| **TD-06** | `ue5_rift_echoes/` (`PythonScriptPlugin` `UncookedOnly`) | **独立 Win64 `.exe` 打包架构阻塞**：玩法 UClass 位于 Editor-only Python，无法打包独立发布包 | Phase 3 `PACKAGING_VERIFICATION.md` 实测 `RunUAT.bat` 退出码 `1` + `PythonScriptPlugin.uplugin` `Type: UncookedOnly` | 短期不影响 UE 5.9 Editor PIE 演示与研发工具链作品集，但限制作为独立游戏分发 | **明确决策**：Phase 4 优先保证 UE 5.9 PIE 极佳可玩性与 AI-Native 工具链闭环；独立 `.exe`（C++ Runtime 迁移）列为 Phase 5 可选里程碑 |
| **TD-07** | `Content/Characters/Mannequins/` (`119` 资产) & `Content/RiftTable/Meshes/` (`28+` 死网格) | **工程资产冗余膨胀**：近一半 `.uasset` 属于历史未触发的骨骼动画与西式原型网格 | `ASSET_INVENTORY.md` 统计 119 个 Mannequin 资产零触发、38 个旧铜炉资产、28+ 旧网格 | 拖慢 AssetRegistry 扫描、干扰内容浏览与打包体积 | 本阶段严禁暴力删除（避免破坏旧回归测试 `test_week4_*`）；新建 `assets_manifest.json` 严格隔离活跃资产与遗留资产 |
| **TD-08** | `ue5_rift_echoes/Config/DefaultEngine.ini` | **UE 5.9 自动写入临时 `AndroidFileServer` SecurityToken**：每次启动编辑器都会脏化工作区 | 多次运行 `UnrealEditor` 后 `git status` 自动出现 `M DefaultEngine.ini` | 易误提交本机临时 Token | 建立启动前/提交前检查脚本或文档规范，绝不提交临时 Token |

---

## 二、受保护路径影响分析（严格遵守 Section 12.1 边界）

以下 6 条历史受保护路径在 **Phase 4A 全程零修改**；在后续 Phase 4B–4F 中的策略如下：
1. **`apps/liaozhai_combat_kernel/`**：**默认保持不修改**！Phase 4B 数值重构通过发布**新版不可变 Release**（如 `rel_p4_rebalance_v2`）调整卡牌数值、敌人生命攻击与初始卡组即可生效；若未来确需扩展新敌人机制（如蓄力/召唤/反击），优先放在 `ue5_rift_echoes/.../enemy_ai_patterns.py` 与 `apps/forge_backend/game_data/balance/`，**无需改动已冻结的 `resolver.py` 核心五行公式**（若确有必要修改，必先提交独立影响分析报批）。
2. **`apps/forge_backend/agents/config_gen_graph.py`**：**永久保持不修改**（历史 Phase 0/1 回归基线）。
3. **`data/releases/` 历史快照（`rel_m1_baseline_v0`, `rel_m1_copy_aligned_v1`）**：**永久不可变、不覆盖**；Phase 4 新数值与 LLM 生成内容均通过 `ReleaseManager` 创建新的不可变版本目录并原子切换 `active_release.json`，随时可一键回滚至 `rel_m1_copy_aligned_v1`。
4. **`data/canonical/`**：不直接破坏旧基线快照 `baseline_snapshot.json`；新版本数据通过版本化 Release 与校验管线演进，保持对历史单测完全向后兼容。
5. **`ue5_rift_echoes/RiftEchoes.uproject`** & **`L_RiftTable_Main.umap`**：**默认不修改**；新玩法迭代全部在 `L_LanruoCourtyard_VS.umap` 及新增主题子地图中进行。
