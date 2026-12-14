# CURRENT_GAME_ASSET_AUDIT — 《聊斋志异 · 五行铸剑》现有代码与 UE 5.9 资产只读盘点

> **盘点纪律**：全部结论均基于对 `D:\Workspace\AegisForge` 真实源码与数据文件的只读核验，未假设任何未存在系统，零修改游戏文件。

---

## 一、核心游戏系统与代码资产盘点

| 系统域 | 真实文件路径 | 体积 / 规模 | 已核实核心类与函数 | 当前状态与复用结论 |
|---|---|---|---|---|
| **共享纯 Python 战斗核** | `apps/liaozhai_combat_kernel/resolver.py` | 12,298 B (321 行) | `WX_SHENG`, `WX_KE`, `FIRST_STRIKE_WEAPON_BONUS`, `apply_damage_to_enemy`, `resolve_burn_tick`, `select_wave1_guaranteed_cards`, `resolve_card_on_target` | **核心基石（直接复用）**：零 UE 依赖，同时驱动 UE 5.9 运行时与数值仿真器，消除两端公式漂移。 |
| **肉鸽规则与地图系统** | `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/liaozhai_systems.py` | 11,220 B (218 行) | `ARCHETYPES`（剑修/符师/鬼道 3 流派）、`CALAMITY_TIERS`（0–5 劫 6 档）、`SHOP_RELIC_POOL`（5 秘宝）、`NODE_TYPE_META`（6 节点类型）、`generate_10_layer_act_map`（10 层 DAG）、`make_upgraded_card`、`generate_shop_stock` | **高价值复用（建议局部抽离）**：纯 Python，零 `unreal` 依赖，但存放于 UE 插件目录；Phase 2 需考虑建立统一数据加载入口。 |
| **UE 5.9 实机玩法主程序** | `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/rift_table_game.py` | 225,234 B (4,251 行) | `RiftTableRuntime`, `_load_card_catalog`, `_load_liaozhai_waves`, `_load_liaozhai_events`, 3D 桌面战斗/HUD/音效/AIGC 实时锻造交互 | **可运行但单体过重（需谨慎对接）**：直接从磁盘 JSON 加载卡牌/妖魔/奇遇，但硬编码绝对路径 `Path("D:/Workspace/AegisForge/...")`（L51–53），且 4,251 行混杂表现层与逻辑层。 |
| **UE 5.9 场景构建器** | `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/rift_table_builder.py` | 93,079 B | 牌桌关卡、材质实例、立绘/特效资产构建脚本 | **只读参考（Phase 2 不自动改写）** |
| **UE 5.9 编辑器工具集** | `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/forge_toolset.py`、`init_unreal.py` | 48,702 B + 2,239 B | UE 编辑器内 Python 自动化工具与启动钩子 | **复用基础**：可作为受控热重载与只读资产检查桥接入口。 |
| **数值审计与 CRN 仿真器** | `apps/forge_backend/services/balance_auditor.py` | 20,980 B (505 行) | `_load_bestiary_waves`, `_simulate_single_run` 等，调用 `liaozhai_combat_kernel` | **必须重构数据源（高优先）**：L20 直接从 `card_art_renderer.CARD_CATALOG` 导入硬编码卡池，**未读取 `ue5_rift_echoes/RawAssets/card_catalog.json`**，存在仿真端与 UE 端卡池漂移隐患！且缺按流派分组标准误与 95% 置信区间统计。 |
| **旧铜炉线后端校验器** | `apps/forge_backend/schemas/datatables.py`、`agents/config_validator.py` | 已有完整 4 层校验器 | `DataTableBundle`, `ConfigValidator`（防 0-ICD 死循环、转卖套利、外键完整性） | **模式可复用（领域需适配）**：其 4 层确定性规则校验思想可直接迁移到聊斋卡牌/遭遇/奇遇校验器，不混用旧铜炉表结构。 |
| **UE 桥接与 MCP 适配层** | `apps/forge_backend/mcp/ue5_adapter.py`、`registry.py`、`server.py` | 693 行 + 注册表 | `UE5BridgeAdapter`, `MockUE5Adapter`, `LiveUE5HttpAdapter`, `UE59DualChannelBridge`（支持 `:30010` Remote Control 与 `:8000` Native MCP） | **可复用抽象（需适配聊斋数据契约）**：当前方法偏向旧铜炉 `DT_ChamberLayouts`，Phase 2 需扩展面向聊斋数据文件与热重载的受控接口。 |

---

## 二、结构化游戏内容与美术资源实测盘点

| 数据/资产文件 | 真实路径 | 实测内容规模 | 关键字段与资产引用核实 |
|---|---|---|---|
| **卡牌目录（UE 运行时真源）** | `ue5_rift_echoes/RawAssets/card_catalog.json` | **24 张差异化卡牌**（11,773 B） | `card_id`, `name_zh`, `tag_zh`, `element` (`FIRE/METAL/WATER/EARTH/WOOD`), `cost`, `target` (`SINGLE_ENEMY/ALL_ENEMIES/SELF`), `damage`, `shield`, `draw`, `energy_gain`, `apply_status`, `temper_mult`, `desc_zh`, `starter_count`（及扩展 `hits`/`apply_burn`/`retain` 等） |
| **妖魔波次表** | `data/liaozhai_bestiary.json` | **5 波遭遇战**（8,382 B） | `wave_num`, `title`, `lore_quote`, `unlock_hint`, `enemies[]`（`slot`, `name`, `story`, `sprite_mi`, `mat`, `hp`, `shield`, `atk`, `element`, `weakness`, `stagger`, `xp`, `ore`, `skin_skill`, `base_pos`, `elite`） |
| **聊斋奇遇事件表** | `data/liaozhai_events.json` | **4 个奇遇 × 3 选项**（4,384 B） | `schema_version="liaozhai-events-v1.0"`, `events[]`（`EVT_XIAOQIAN`, `EVT_YINGNING`, `EVT_LAOSHAN`, `EVT_LUPAN_HEART`），每项含 `label`, `effect_desc`, `action`, `tint` |
| **AIGC 质检清单** | `data/aigc_sprite_qa_manifest.json`、`data/aigc_vfx_qa_manifest.json` | 3,878 B + 2,574 B | 立绘抠图与加法特效贴图 QA 记录 |
| **UE 5.9 工程与包路径** | `ue5_rift_echoes/RiftEchoes.uproject` | 1,209 B + `.mcp.json` | `/Game/RiftTable/{Textures,Materials,Meshes,Audio,Fonts/F_RiftChinese}`；含 `Saved/ToolsetDevManifests/*.json`（UE 5.9 原生 Toolset 清单） |
| **既有自动化测试** | `tests/test_liaozhai_combat_kernel_and_bugs.py`、`test_balance_auditor_and_events.py`、`test_ue59_project_and_mcp_bridge.py` | 全量 205 测试的一部分 | 已具备纯 Python 战斗核、24 张卡、10 层地图、奇遇 Schema、Mock UE5 桥接回归测试；**但尚无真实 UE 5.9 PIE 自动化验收脚本**（UE PIE 维持 `NOT_RUN`）。 |

---

## 三、盘点暴露的 4 项必须重构项（Phase 2 前置改造清单）

1. **消除卡池双真源漂移**：`balance_auditor.py` 依赖 `card_art_renderer.CARD_CATALOG`，而 `rift_table_game.py` 读取 `ue5_rift_echoes/RawAssets/card_catalog.json`。Phase 2 必须确立**单一版本化内容目录真源**，仿真器与 UE 5.9 强制读取同一校验过的 JSON/Manifest。
2. **消除 `rift_table_game.py` 硬编码绝对路径与内联 HTTP 直写**：L51–53 写死 `D:/Workspace/AegisForge/...` 应改为基于 `_REPO_ROOT` 解析并支持指向审批后发布清单（带回滚指针）；L58–60 的未审批实时锻造接口不能替代受控发布管线。
3. **补齐结构化数据版本与追溯 ID**：当前 `card_catalog.json` 与 `liaozhai_bestiary.json` 缺少 `schema_version`、`content_version`、`design_source_id`（指向 GDD 节点与审批 ID），无法实现“从游戏实体反查 GDD 设计目标与审批记录”。
4. **解耦离线仿真策略与统计口径**：`balance_auditor.py` 当前随机抽取 3 流派混算总胜率，未输出分流派、分劫数（0–5 劫）的配对 CRN 胜率差值 $\Delta$、标准误与 95% 置信区间，无法支撑严谨数值决策。
