# Phase 5 — 第二款游戏交付报告：《夜巡司：百鬼档案》（UE 5.9 实时俯视角动作探索切片）

## 1. 游戏定位与独立性声明

- **游戏名称**：《夜巡司：百鬼档案》（`nightwatch_action_roguelite`）
- **核心类型**：**实时俯视角动作探索 Roguelite**（完全独立于游戏 #1《聊斋志异·五行铸剑》的回合制卡牌玩法）
- **独立运行时与隔离地图**：
  - 独立 UE 5.9 关卡：`/Game/NightWatch/Maps/L_NightWatch_Alley`（`ue5_rift_echoes/Content/NightWatch/Maps/L_NightWatch_Alley.umap`）
  - 独立运行时代码：`ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/nightwatch/nightwatch_game.py`
  - 独立内容发布目录：`data/nightwatch_releases/`（Active Release：`nw_rel_v1_lantern_wraith`）
  - 零侵入边界：未复用或修改 `apps/liaozhai_combat_kernel/`、`rift_table_game.py` 或任何游戏 #1 历史 Release。

## 2. 完整实时玩法循环与操作体系

| 系统模块 | 实现细节 | 状态 |
|---|---|---|
| **实时移动与走位** | `WASD` / 方向键实时二维平面移动，带场地边界碰撞限制 | `UE5_PIE_VERIFIED`（自动驱动）/ `HUMAN_PLAYTESTED = NOT_VERIFIED` |
| **近战斩击** | `鼠标左键` / `J` 触发扇形近战斩击（带冷却、命中判定、伤害反馈） | `UNIT_TESTED` + `UE5_PIE_VERIFIED` |
| **无敌帧闪避翻滚** | `空格` 触发短距冲刺与无敌帧（`dodge_iframe > 0` 期间免疫伤害，HUD 实时显示冷却倒计时） | `UNIT_TESTED` + `UE5_PIE_VERIFIED` |
| **主动技能·镇魂灯诀** | `E` 释放范围震荡护灯（AoE 伤害 + 击退/打断提示，带冷却计时） | `UNIT_TESTED` + `UE5_PIE_VERIFIED` |
| **3 处线索调查主线** | 地图内置 3 处可交互线索点（`残破白纸灯`、`古井残魂印`、`血书巡夜梆`），按 `F` 勘验推进 `0/3 → 3/3` 并提升角色属性、召唤区域 Boss | `UNIT_TESTED` + `UE5_PIE_VERIFIED` |
| **3 种实时 AI 敌人原型** | 1) `怨灵游魂`（`WRAITH_CHASER` 近战追击）；2) `纸灯鬼卒`（`LANTERN_RANGED` 中距游走发射弹幕）；3) `提灯魅影·夜巡首领`（`AREA_BOSS` 二阶段 AoE 幽冥灯爆预警圈） | `UNIT_TESTED` + `UE5_PIE_VERIFIED` |
| **胜负闭环与重开** | 击败区域 Boss 进入 `VICTORY`，生命归零进入 `DEFEAT`，按 `R` 重开并完整复位状态 | `UNIT_TESTED` + `UE5_PIE_VERIFIED` |

## 3. 原创 AIGC 美术资产与数据真源

- **数据 Release**：`nw_rel_v1_lantern_wraith`
  - `manifest_sha256`：`af426cf61f5f76423cf05ff0b902791a4146a65a00946ca61f7db505ce647d2a`
  - 包含：`action_enemies.json`（3 种敌人行为参数）、`investigation_quest.json`（3 处线索与 Boss 触发规则）、`manifest.json`（SHA-256 校验清单）。
- **原创 Nano Banana AIGC 资产**：
  - 资产名：`T_NW_LanternWraith`（`ue5_rift_echoes/RawAssets/NightWatchArt/T_NW_LanternWraith.png`）
  - QA 实测：`1024×1024` POT RGBA，`foreground_ratio=0.2208`，`border_leak_ratio=0.0`，`bbox_height_ratio=0.9414`，`passed=true`
  - UE 5.9 实机导入资产：`/Game/NightWatch/Textures/T_NW_LanternWraith`、`/Game/NightWatch/Materials/MI_NW_LanternWraith`

## 4. UE 5.9 D3D12 实机 PIE 验收证据

- **证据文件**：`artifacts/phase5/phase5_nightwatch_gui_pie_evidence.json`
- **引擎版本**：`5.9.0-61469031+++UE5+Release-5.9`
- **运行结果**：`status = PASSED`，耗时 `7.02s`，4/4 里程碑全部触发：
  1. `nightwatch_release_loaded`：`nw_rel_v1_lantern_wraith`（SHA-256 校验一致）
  2. `nightwatch_aigc_texture_loaded`：`/Game/NightWatch/Textures/T_NW_LanternWraith`
  3. `explore_clues_and_actions_verified`：`dodged=true`，`clues_collected=3`，`boss_spawned=true`
  4. `boss_lantern_wraith_phase2_and_victory`：`boss_phase2=true`，`final_phase="VICTORY"`，`hero_hp=94`，`hero_atk=24`
- **纯 UE 5.9 GPU 实机截屏**：
  - `artifacts/phase5/screenshots/01_nightwatch_explore_and_clues.png`（初始探索、3 处线索点、实机 HUD、Nano Banana 妖灵立绘与 Release 版本号清晰可见）
  - `artifacts/phase5/screenshots/02_nightwatch_boss_lantern_wraith.png`（线索 `3/3`、区域 Boss `提灯魅影·夜巡首领 100/210` 二阶段红色 AoE 预警圈与金色镇魂灯诀冷却倒计时清晰可见）

## 5. 诚实限制与待办

1. **真人试玩状态**：`HUMAN_PLAYTESTED = NOT_VERIFIED`。本次 PIE 验收为自动化事件驱动验证（在 `PLAY_ACTIONS` 中调用 `NightWatchRuntime` 真实状态机接口推进线索并触发二阶段），尚待真人操作键鼠评估手感、碰撞箱和节奏曲线。
2. **场景视觉层次**：当前 `L_NightWatch_Alley` 采用俯视角网格化实时战术画布 + 原创 Nano Banana 角色立绘，尚未构建 3D 巷道建筑群与实时体积雾光影，可作为下一阶段美术迭代重点。
3. **打开试玩方式**：在 UE 5.9 编辑器中打开 `/Game/NightWatch/Maps/L_NightWatch_Alley`（`init_unreal.py` 已自动绑定 `NightWatchGameMode`），点击绿色 Play（PIE）即可直接用 `WASD` / `左键/J` / `空格` / `E` / `F` / `R` 游玩。
