# AegisForge Phase 3.1 — 只读基线复核与实施计划 (`PHASE3_1_BASELINE_AND_PLAN.md`)

## 1. 只读基线核验结果

| 检查项 | 实测值 | 状态 |
|---|---|---|
| 项目目录 | `D:\Workspace\AegisForge` | 已确认 |
| 当前分支 | `feat/phase3-playable-vertical-slice` | 匹配基线 |
| 当前 HEAD | `f94b5d2e650edf82f1b277ed178272a7bef9f581` | 匹配基线 |
| 工作区状态 | 仅存在未跟踪只读审计文件 `artifacts/phase3_playable_vertical_slice/INDEPENDENT_AUDIT_REPORT.md`（`18,925 bytes`），其余已跟踪文件 `0` 修改 | 干净 |
| UE 5.9 垂直切片地图 | `ue5_rift_echoes/Content/RiftTable/Maps/L_LanruoCourtyard_VS.umap`（`127,229 bytes`，SHA-256 `b7377b2e77587cfa324d41bed63db6d86bbc9682e4ec2c5e39c10aafc1cbbe09`） | 完好 |
| 受保护正式地图 | `ue5_rift_echoes/Content/RiftTable/Maps/L_RiftTable_Main.umap` | 未修改（`diff=0`） |
| 受保护路径（6 项） | `apps/liaozhai_combat_kernel/`、`apps/forge_backend/agents/config_gen_graph.py`、`data/releases/`、`data/canonical/`、`ue5_rift_echoes/RiftEchoes.uproject`、`L_RiftTable_Main.umap` | 全部 `diff=0` |
| 开发数据库 | `data/aegisforge_dev.db`（`172,032 bytes`，`2026/12/13 15:27:56`） | 未修改 |

---

## 2. 真实源码行号与缺陷根因复核

经直接读取源码核对，独立审计报告指出的核心问题全部属实，且进一步定位到以下源码级细节与边界隐患：

1. **测试覆盖虚标（`tests/test_phase3_playable_slice_eval_harness.py`）**：
   - `test_eval_28`（L331–337）、`test_eval_31`（L370–375）、`test_eval_34`（L394–402）仅执行局部整数减法或字典 `update()`，未调用 `RiftTableRuntime` 业务函数；`test_eval_30`（L346–367）调用了 `resolve_card_on_target`，但奖励结算仅为 `65 + spec.reward_config.victory_gold` 局部加法，未调用 `_on_wave_cleared()` / `_finish_wave_clear_transition()` / `_pick_reward()`。
   - **根因**：`rift_table_game.py` 顶层 `import unreal`（L31）在宿主机纯 Python `pytest` 环境下抛出 `ModuleNotFoundError`，导致原测试绕过了 `RiftTableRuntime` 类。

2. **敌方回合、致死结算与重开闭环边界漏洞（`rift_table_game.py`）**：
   - **重开残留漏洞（`start_new_run` L859–932）**：当 `open_class_select=True` 时，未重置 `turn_num`、`hero_shield`、`flying_card`、`hero_dash`、`enemy_turn_queue`、`enemy_turn_timer`、`combo_mult`、`temper_mult`、`reaction_refunds`、`last_turn_elements`、`draw_pile`、`discard_pile`、`reward_choices`、`selected_hand_idx`，且在 `DEFEAT`（`hero_hp=0`）后按 `[R]` 返回择道页时顶部血量仍残留 `0`。
   - **反伤与致死同帧竞态（`_step_enemy_turn` L2700–2728）**：敌方攻击在扣减英雄生命前先触发 `HEX_IRON_WALL` / `hero_thorns` 反伤（L2702–2705）。若反伤击杀最后一名敌人且同次攻击的剩余伤害将英雄打至 `0` 血，会先触发 `_grant_xp_and_loot` 打开 `HEX_CHOICE` 或波次清理，造成死亡与胜利/升级状态冲突。
   - **死亡/通关后非法操作防护缺口**：`_step_enemy_turn`（L2626）入口缺少 `self.phase == "ENEMY_TURN"` 守卫；`_step_bagua_barrage`（L3051）在 `DEFEAT`/`VICTORY` 下仍可能继续执行；`fuse_two_hand_cards`（L1849）缺少 `self.phase == "PLAYER_TURN"` 守卫；缺少统一的幂等 `_enter_defeat()` 入口防止重复结算。

3. **PIE 事件采集器异步采样失真（`ue5_rift_echoes/Tools/phase3_gui_pie_demo_driver.py`）**：
   - `_play_card()`（`rift_table_game.py` L2040–2047）创建 `0.16s~0.20s` 的异步 `self.flying_card`，真实扣血发生在后续 `tick()` 调用的 `_resolve_card_impact()`（L3072）。
   - 原驱动在 `p == 55`（L279–286）调用 `_play_card()` 后同一帧同步读取 `tgt["hp"]`，且首轮连打两张牌直接清场跳过 `end_player_turn()`，导致 `ember_play` 采样失真且敌方回合从未在 PIE 中执行。

4. **LevelSpec 运行时贯通边界（`lanruo_level_builder.py` & `rift_table_game.py`）**：
   - `generated_level_spec.json` 中的 `reward_config`（`victory_gold=45`, `bonus_ore=2`, `grant_card_reward_choices=3`, `grant_hex_on_level_up=true`）与 `encounter_config`（`wave_indices`, `starting_calamity_tier`, `guaranteed_wave1_shield_and_attack`）此前未被 `RiftTableRuntime` 读取（`_finish_wave_clear_transition` L2377 硬编码普通战铜钱 `+38`）。
   - 场景 3D 交互点 `ACT_EndTurnBell`、`ACT_ForgeAnvil`、`PROP_DeckStack` 此前仅有特效/动画引用，未绑定鼠标 3D 投影点击触发。

---

## 3. 修改边界与保护承诺

### 允许修改 / 新增的文件
- **局部修复**：
  - `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/_headless_unreal_shim.py`（新增：仅承载宿主机无 UE 进程时的 `Vector`/`Rotator`/`LinearColor`/`Key` 值结构体与空装饰器，**零业务逻辑 Mock**）
  - `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/rift_table_game.py`（局部补齐：幂等 `_enter_defeat`、同帧反伤致死顺序、死亡后非法操作守卫、`start_new_run` 全字段重置、`combat_events` 结算事件账本、`LevelSpec` `reward_config`/`encounter_config`/出生点/3D 交互点贯通）
  - `ue5_rift_echoes/Tools/phase3_gui_pie_demo_driver.py`（重构为基于真实结算事件与 `flying_card is None` 状态判定的 PIE 验证采集器，覆盖卡牌结算、敌方回合反击扣盾扣血、`DEFEAT` 终态、重开、`REWARD` 与 `VICTORY` 终态）
  - `tests/test_phase3_playable_slice_eval_harness.py`（重写 `test_eval_28/30/31/34` 并新增多敌人回合、死敌跳过、异步飞行结算、终局 `VICTORY` 等真实 `RiftTableRuntime` 业务函数测试）
- **新增 Phase 3.1 独立交付目录 `artifacts/phase3_1/`**：
  - `PHASE3_1_BASELINE_AND_PLAN.md`（本文档）
  - `PLAYER_PLAYTEST_GUIDE.md`
  - `PHASE3_1_IMPLEMENTATION_REPORT.md`
  - `PHASE3_1_TEST_COVERAGE_AUDIT.md`
  - `GIT_CHANGE_REPORT.md`
  - `phase3_1_gui_pie_evidence.json` 及 `artifacts/phase3_1/screenshots/` 实机截图

### 绝对不修改的受保护路径（严格保持 `diff=0`）
- `apps/liaozhai_combat_kernel/`
- `apps/forge_backend/agents/config_gen_graph.py`
- `data/releases/`
- `data/canonical/`
- `ue5_rift_echoes/RiftEchoes.uproject`
- `ue5_rift_echoes/Content/RiftTable/Maps/L_RiftTable_Main.umap`
- `artifacts/phase3_playable_vertical_slice/` 下全部历史交付物与 `INDEPENDENT_AUDIT_REPORT.md`（原样保留，零字节改动）
