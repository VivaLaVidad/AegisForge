# AegisForge Phase 3.1 实施报告 (`PHASE3_1_IMPLEMENTATION_REPORT.md`)

- **阶段**：Phase 3.1 — Gameplay Closure & Human Verification Preparation
- **项目**：`D:\Workspace\AegisForge`（《聊斋志异·五行铸剑：兰若寺荒庭》）
- **基线来源**：`feat/phase3-playable-vertical-slice @ f94b5d2e650edf82f1b277ed178272a7bef9f581` + 独立审计报告 `artifacts/phase3_playable_vertical_slice/INDEPENDENT_AUDIT_REPORT.md`（SHA-256 `a5ae06a45f0d0b8f...`，原样未改动）

---

## 一、本阶段修复的真实问题清单

### 1. 敌方回合、致死结算与重开闭环（`rift_table_game.py`）
- **新增幂等 `_enter_defeat(killer_name)`**：英雄生命归零时立即锁定 `phase = "DEFEAT"`、清空 `flying_card`/`action_queue`/`enemy_turn_queue`/`bagua_barrage_queue`/`hex_choices`、展示 `UI_Banner_Defeat` 并仅写入一次 `RUN_DEFEAT` 结算事件，杜绝重复结算。
- **修复同帧反伤与致死竞态（`_step_enemy_turn`）**：先扣减英雄护盾与生命并立即判定 `hero_hp <= 0 -> _enter_defeat()`；仅当英雄存活时才执行 `HEX_IRON_WALL` / `hero_thorns` 反伤，并在反伤清空最后一名敌人时正确调用 `_on_wave_cleared()`。
- **补齐死亡/通关后非法操作守卫**：为 `_step_enemy_turn`、`fuse_two_hand_cards`、`_step_bagua_barrage` 补齐阶段守卫，确保 `DEFEAT`/`VICTORY` 下出牌、换牌、转行、打铁、夺舍、大招、熔炼均不改变任何状态。
- **修复 `start_new_run()` 状态残留**：补齐 `turn_num`、`hero_shield`、`hero_hp`/`hero_max_hp`/`gold`、`energy`、`combo_mult`、`temper_mult`、`flying_card`、`enemy_turn_queue`、`action_queue`、`draw_pile`/`discard_pile`/`hand`/`enemies`/`reward_choices`/`combat_events` 全量重置，连续重开零残留。
- **修复升级清场丢失 `bonus_ore` 漏洞**：将 `bonus_ore` 发放统一收口至 `_finish_wave_clear_transition()`（并做终态幂等保护），无论是否因升级先经过 `HEX_CHOICE`，波次清场矿石与铜钱奖励均精准生效。

### 2. 结构化战斗结算事件账本与 PIE 事件采集器修复
- **`RiftTableRuntime._emit_combat_event()`**：在真实结算完成点（而非动画启动帧）写入带递增 `seq` 与时间戳的 `CARD_IMPACT_RESOLVED`、`BURN_DOT_RESOLVED`、`ENEMY_ACTION_RESOLVED`、`WAVE_CLEARED`、`RUN_DEFEAT`、`RUN_VICTORY` 事件。
- **`ue5_rift_echoes/Tools/phase3_gui_pie_demo_driver.py`**：
  - 移除出牌同帧同步读血 Bug，改为等待 `sess.flying_card is None` 且出现新 `CARD_IMPACT_RESOLVED` 事件后采样。
  - 所有里程碑默认初始化为 `"NOT_TRIGGERED"`，未触发事件如实保留 `"NOT_TRIGGERED"`（如本轮 Flow 1 Turn 2 中 `阴司纸人童` 掷出 `GUARD` 护体意图，采集器如实记录 `enemy_turn_hero_hp_damage: "NOT_TRIGGERED"` 而非伪造成功；直接掉血至 0 血在 Flow 2 炼狱 5 劫 7 回合自然受击中被完整记录）。

### 3. UE 5.9 实机 GUI PIE 全闭环验证结果 (`artifacts/phase3_1/phase3_1_gui_pie_evidence.json`)
- **执行环境**：真实 UE 5.9 (`5.9.0-61469031+++UE5+Release-5.9`) D3D12 `UnrealEditor.exe`，加载 `/Game/RiftTable/Maps/L_LanruoCourtyard_VS`，退出码 `0`（总耗时 `85.1s`，PIE 持续 `27.52s`）。
- **已实机验证并产出纯 UE GPU 截图（全部经人工视觉复核）**：
  1. `CARD_IMPACT_RESOLVED`（`seq=1, ts=2.6502`）：`CARD_EmberSlash` 异步飞行结束后真实命中 `画皮恶鬼`（`hp_before=34 -> hp_after=0, burn_stacks=5, reaction_kind="SHENG"`），彻底消除 Phase 3 证据自相矛盾。
  2. `ENEMY_ACTION_RESOLVED`（`seq=3, ts=3.3882`）+ `screenshots/01_pie_enemy_turn_damage.png`：`阴司纸人童` 真实执行 `ATK 5`，英雄护盾 `12 → 7` 真实吸收。
  3. `RUN_DEFEAT`（`seq=28, ts=18.9059, turn_num=7, killer_name="画皮恶鬼"`）+ `screenshots/02_pie_defeat_screen.png`：炼狱 5 劫自然回合受击归零（`生命 0 / 78`、飘字 `-10 生命!`、失败横幅与功德竹简），死后非法操作被阻断（`blocked=true`），随后 `start_new_run(open_class_select=True)` 干净重置为 `CLASS_SELECT`（`hero_hp=78, wave_idx=0, turn_num=1`）。
  4. `WAVE_CLEARED`（`seq=4, ts=19.942, gold_gain=45, gold_after=110, ore_bonus=2`）+ `screenshots/03_pie_reward_settlement.png`：第 1 波清场经 `LevelSpec.reward_config` 发放 `+45` 铜钱并展示 4 张奖励卡。
  5. `RUN_VICTORY`（`seq=7, ts=21.0669, wave_idx=4, current_layer=9`）+ `screenshots/04_pie_victory_screen.png`：终局 Boss 节点清场进入 `VICTORY`（诚实说明：该 PIE 演示步骤为在有限时间内展示终态，直接切入 `act_map[-1][0]` 并设定 `weapon_level=5, bonus_card_dmg=40`，已显式记录于证据 JSON `note` 字段）。

---

## 二、LevelSpec 配置贯通分类矩阵（诚实分类，绝不虚构）

| LevelSpec 字段 | 当前分类 | 实际消费位置 | 对游戏行为的实际影响 |
|---|---|---|---|
| `player_spawn` | **GAMEPLAY_ACTIVE**（真实影响玩法） | `lanruo_level_builder.py` + `rift_table_game.py::__init__` | 决定 UE5 `HERO_PAWN` 实体位置与运行时 `hero_base_loc` |
| `enemy_spawns` | **GAMEPLAY_ACTIVE**（真实影响玩法） | `lanruo_level_builder.py` + `rift_table_game.py::_start_wave` | 决定 `ENEMY_SLOT_0/1` 场景站位及战斗运行时敌人坐标 |
| `encounter_config` | **GAMEPLAY_ACTIVE**（真实影响玩法） | `rift_table_game.py::__init__` & `_start_wave` | 驱动初始劫难等级、生效波次映射 `active_waves`、第 1 波起手保底抽牌开关 |
| `reward_config` | **GAMEPLAY_ACTIVE**（真实影响玩法） | `rift_table_game.py::_grant_xp_and_loot` & `_finish_wave_clear_transition` | 真实驱动普通战 `+45` 铜钱、`+2` 矿石、奖励选牌张数（3+1）与升级海克斯开关 |
| `interaction_points` | **GAMEPLAY_ACTIVE**（真实影响玩法） | `lanruo_level_builder.py` + `rift_table_game.py::trigger_scene_interaction` & `tick` | 全部 5 个 3D 场景交互点均已绑定运行时点击响应（铜铃结束回合/重开、铁砧锻造、牌堆查牌、祭坛领奖、山门进图） |
| `asset_references` | **GAMEPLAY_ACTIVE**（构建校验+资产加载） | `level_authoring.py` (`CHK_10`) + `lanruo_level_builder.py` | 校验并加载全部 25 个真实 UE 磁盘 `.uasset` |
| `props` | **VISUAL_ONLY**（仅视觉展示） | `lanruo_level_builder.py` | 8 个灯笼/铜炉/石柱静态网格体，营造兰若古刹氛围，不参与战斗规则 |
| `region_definitions` | **VISUAL_ONLY / VALIDATION_ONLY** | `level_authoring.py` (`CHK_06/07`) + `lanruo_level_builder.py` | 参与 4 区域连通图校验并生成无碰撞锚点底座，当前无运行时自由行走移动逻辑 |
| `scene_bounds` | **VALIDATION_ONLY**（仅 JSON 校验） | `level_authoring.py` (`CHK_01/02/03`) | 仅约束出生点/道具坐标合法性；`TABLE_Playmat` 因贴图 UV 比例固定保持 `(14.4, 9.2, 1.0)` 未动态缩放 |
| `validation_constraints` | **VALIDATION_ONLY**（仅 JSON 校验） | `level_authoring.py` + `lanruo_level_builder.py` 建图前调用 | 建图前执行 10 项约束，尚未在建图后对 UE 场景物理碰撞体做二次引擎内射线校验 |

---

## 三、诚实说明：尚未解决的限制

1. **真人 GUI PIE 试玩尚未由人类执行**：本阶段已完成 `PLAYER_PLAYTEST_GUIDE.md` 准备，但自动化驱动不可替代真人鼠标/键盘试玩（`human_playtest_performed: false`）。
2. **独立 Windows `.exe` 打包仍受 UE5 Python 架构阻塞**：沿用 Phase 3 实证结论，未在 Phase 3.1 修改 `RiftEchoes.uproject` 或移植 C++ Runtime。
3. **无真实 LLM 联网调用**：按本阶段策略未扩建 LLM 平台层，留待真人试玩验证通过后进入下一阶段。
