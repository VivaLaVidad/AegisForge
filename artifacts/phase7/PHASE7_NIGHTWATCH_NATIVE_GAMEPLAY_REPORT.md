# Phase 7 — 《夜巡司》UE 5.9 原生 3D 玩法迁移与《五行铸剑》体验优化报告

## 1. UE 5.9 原生运行时 vs 嵌入式 Python 职责边界（诚实现状）

| 子系统 | Phase 6 状态 | Phase 7 升级后真实状态 | 归类 |
|---|---|---|---|
| **玩家角色与移动** | 仅 Python 坐标 `(px, py)` | **原生 UE 5.9 `NightWatchHeroCharacter(unreal.Character)`**，由 `NightWatchGameMode.default_pawn_class` 生成、`NightWatchController` 接管，通过 `CharacterMovementComponent.add_movement_input` 驱动移动与胶囊体碰撞 | **UE5 原生运行时** |
| **3D 关卡空间与摄像机** | 2D HUD 全屏遮挡网格 | **真实 3D UE 5.9 关卡 `L_NightWatch_Alley`（29 个 3D Actor）**：3D 青石板地面、古砖外墙、窄巷咽喉翼墙、4 根 3D 石柱、可开关碰撞的 3D 东侧结界门 `NW_SealGate`、月光与 5 盏点光源、动态跟随 3D 摄像机 `CAM_NightWatch_TopDown` | **UE5 原生 3D 渲染与碰撞** |
| **HUD 展示层** | 绘制整个游戏背景与场景 | **纯透明叠加 HUD（`NightWatchHUD`）**：彻底移除不透明 2D 背景，仅通过 `self.project()` 将多帧动画精灵、血条、预警圈与飘字投影锚定到 3D 世界坐标 | **HUD 展示层** |
| **战斗判定与手感** | 纯 2D 距离判定 | 接入 UE 5.9 原生 `SystemLibrary.sphere_trace_multi` + 新增 **Hit Stop（0.045s/0.065s）** 与 **3D 击退**；无头单测模式自动回退确定性几何判定 | **UE5 原生 Trace + Python 结算** |
| **敌人 AI 与生成** | Python `NightWatchRuntime` | 已定义 `NightWatchEnemyCharacter(unreal.Character)`；实测 `AIBlueprintHelperLibrary.spawn_ai_from_class` 在当前无 NavMesh/BT 地图下返回 `None`（`native_enemy_pawns_spawned=0`），故 5 种敌人 AI 仍由 `NightWatchRuntime` 在 PIE 60Hz `receive_tick` 结算并投影至 3D 坐标 | **Python 运行时（诚实标注未完成原生 AIController 迁移）** |

## 2. 《夜巡司：百鬼档案》Phase 7 核心玩法升级

- **5 种差异化实时妖魔协同作战**：
  1. `怨灵游魂`（近战追击压迫空间）；
  2. `纸灯鬼卒`（远程弹幕威胁，可利用 3D 石柱挡弹幕）；
  3. `影刃夜叉`（高机动红线突刺，撞击 3D 石柱触发 1.25 秒眩晕与 +25% 破防增伤）；
  4. **新增 Agent 端到端产出：`幽冥纸傀`（`NW_ENM_PaperPuppet`，`CURSE_SUPPORT`）** — 保持中后排距离，在玩家脚下施放延迟引爆的青红纸符咒阵（造成伤害 + 1.6 秒减速），迫使玩家绕柱突进优先斩杀；
  5. `提灯魅影·夜巡首领`（二阶段真实范围红圈幽冥灯爆 + 召唤怨灵护卫）。
- **窄巷咽喉 + 3 区域空间探索**：西侧庭院（出生与线索一）→ 窄巷咽喉翼墙 → 中央四柱大厅（线索二/三 + 4 巡逻/控场妖魔）→ 东侧结界门后祭坛 Boss 战区。

## 3. 《五行铸剑》Stage F 针对性品质优化

- 在 `rift_table_game.py` 中为三大流派联动加入**防滚雪球回合上限**：金系碎甲追击每回合上限 2 次（防止无限刷盾），火系离火丹炉与木水青莲玉露维持每回合 1 次，并新增 `phase7_build_telemetry` 记录流派触发分布。
- 严格保护 `apps/liaozhai_combat_kernel/`、`data/releases/active_release.json` 与 `data/canonical/` 零改动。

## 4. 诚实技术限制与下一阶段建议

1. **3D 材质曝光调优**：`MI_NW_AlleyGround` / `MI_NW_AlleyWall` 复用 `M_BackdropBase`（自发光）在 UE 5.9 自动曝光下偏亮，下一步应新建标准 Lit `BaseColor` 主材质并添加 `PostProcessVolume` 锁定夜间 EV100 曝光。
2. **原生敌人 AIController**：需在 `L_NightWatch_Alley` 烘焙 `NavMeshBoundsVolume` 并配置最小 `StateTree` 资产，使 `NightWatchEnemyCharacter` 由原生 `AAIController` 驱动寻路。
3. **真人试玩状态**：`HUMAN_PLAYTESTED = NOT_VERIFIED`。
