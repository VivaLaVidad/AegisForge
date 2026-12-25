# Phase 8 — 《夜巡司：百鬼档案》游戏品质升级与原生 UE 5.9 实机报告

## 1. Phase 8 相比 Phase 7 的实质性飞跃

| 维度 | Phase 7 遗留缺陷 | Phase 8 真实修复与升级 | 实机证据 |
|---|---|---|---|
| **3D 材质与光照** | 复用自发光母材质 `M_BackdropBase`，自动曝光下地面惨白过曝 | 新建标准 **DefaultLit PBR 主材质 `M_NW_LitSurface`**（`BaseColor` + `Roughness=0.86` + `Specular=0.08`，零自发光），重建 `MI_NW_AlleyGround`/`MI_NW_AlleyWall` 并添加 `NW_NightExposurePPV` 锁定夜间曝光 | 3D 青石板砖纹、暗黑古砖墙与红符清晰呈现（见 `01_p8_pbr_lit_3d_alley_blood_mask.png`） |
| **原生 UE 5.9 敌人 Pawn** | `native_enemy_pawns_spawned = 0` | 在 `L_NightWatch_Alley` 配置 `NW_AlleyNavMesh`（`NavMeshBoundsVolume`）与 5 个原生 `Character` 敌人槽位（UE5 自动分配 `AIController0..4`），PIE 运行时实时绑定与同步 | **`native_enemy_pawns_spawned = 5`**，Outliner 实测 `42个Actor` 含 `AIController0..4` |
| **战斗打击感与反制深度** | 缺少暴击层次与破防博弈，影刃夜叉预警偏短（0.55s） | 新增**三段斩必暴击（`1.65x`、`暴击 -38!`、微震屏与 Hit Stop）**；新精英 **`血灯傩面·赤煞`**（金面格挡反伤，必须用 `[E]` 镇魂灯破防）；Agent 案例 3 将影刃夜叉突刺预警延长至 **`0.85s`** 并启用双轨预警 | PIE 实测 `crits_landed=2`、金面破防与 Boss 二阶段胜利闭环 |
| **局内品质遥测** | 无系统化局内战斗数据 | 实装 `run_telemetry` 采集攻击命中率、暴击数、闪避规避次数、技能使用数、受击来源伤害分布与死因 | 实机 PIE 落盘 `attacks_attempted=3, attacks_hit=3, crits_landed=2, dmg_by_enemy={...}` |

## 2. 职责边界诚实说明

- **UE 5.9 原生运行时**：`NightWatchHeroCharacter`（移动与胶囊体碰撞）、5 个 `NW_EnemySlot_0..4` 原生 `Character` + `AIController0..4`、3D PBR Lit 夜巷/石柱/窄巷翼墙/结界门碰撞、Sphere Trace 判定、10 项 `SoundWave` 播放与 PostProcess 曝光控制。
- **Python 规则层（PIE 内 60Hz）**：确定性伤害公式、三段连击/金面格挡/咒阵/Boss 阶段状态机与局内遥测；**零 LLM 参与帧级战斗计算**。
- **HUD 展示层**：纯透明叠加（血条、冷却、法器与 3D 投影精灵帧表）。

## 3. 真人试玩清单（当前 `HUMAN_PLAYTESTED = NOT_VERIFIED`）

请在 UE 5.9 打开 `/Game/NightWatch/Maps/L_NightWatch_Alley`（自动绑定 `NightWatchGameMode`）点击 Play 亲自试玩并核对：
1. 进场能否一眼看懂西庭院 → 窄巷 → 四柱大厅 → 东祭坛结界门的探索路线？
2. `WASD` 走位、三段斩（第 3 段必暴击）与空格无敌闪避手感是否顺手？
3. 面对`血灯傩面·赤煞`金面格挡时，用 `[E]` 镇魂灯破防是否直观？
4. 延长至 `0.85s` 的`影刃夜叉`突刺预警是否容易读懂并引诱撞柱眩晕？
5. 10 项音效音量与暗黑夜巷光照对比度是否舒适？（注：截屏左上角可见“需要重建寻路网格体”提示，在编辑器按 `Build Paths` 烘焙一次 NavMesh 即可消除。）
