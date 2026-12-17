# AegisForge Phase 3.1 测试覆盖真实性审计报告 (`PHASE3_1_TEST_COVERAGE_AUDIT.md`)

> **核心纪律**：本报告严格区分 **“纯 Python 运行时真实业务函数测试”**、**“纯数据/Schema/资产校验测试”** 与 **“真实 UE 5.9 GUI PIE 引擎内验证”**，绝不把纯 Python `pytest` 冒充为 UE 5.9 实机测试。

---

## 一、Phase 3.1 核心修复项对照

| 原审计缺陷测试 | Phase 3 原实现（问题） | Phase 3.1 修复后实现（真实业务调用链） | 覆盖分类 |
|---|---|---|---|
| `test_eval_28` | 5 行局部整数减法，零业务调用 | 实例化真实 `RiftTableRuntime` → `select_archetype(0)` → `end_player_turn()` → `tick()` 驱动 `_step_action_queue()` + `_step_enemy_turn()`，验证双敌人按序攻击、护盾优先吸收、剩余伤害扣血、`shield==0` 边界与 `ENEMY_ACTION_RESOLVED` 事件 | **真实业务函数测试（纯 Python）** |
| `test_eval_30` | 奖励仅为 `65 + 45` 局部加法 | 实例化带 `generated_level_spec.json` 的真实 `RiftTableRuntime` → 真实 `_play_card()` + `tick()` 异步结算击杀第 1 波 → `_pick_hex_augment(0)` → 真实 `_on_wave_cleared()` / `_finish_wave_clear_transition()` 验证 `+45` 铜钱、`+2` 矿石、4 张选牌 → 真实 `_pick_reward(0)` 入牌库并进入 `ACT_MAP` | **真实业务函数测试（纯 Python）** |
| `test_eval_31` | 4 行局部循环减法，零业务调用 | 实例化真实 `RiftTableRuntime` → 敌方回合真实致死攻击触发 `_enter_defeat()` → 验证 `phase=="DEFEAT"`、`hero_hp==0`、反伤同帧竞态不误跳 `HEX_CHOICE`/`REWARD`、重复结算阻断（`RUN_DEFEAT` 仅 1 次）、死后 8 项非法操作全部无副作用 | **真实业务函数测试（纯 Python）** |
| `test_eval_34` | 局部 `dict.update()`，未调 `start_new_run()` | 污染真实 `RiftTableRuntime` 全量状态（含 `DEFEAT`/`flying_card`/`enemy_turn_queue`/`hex_augments`/`weapon_level`）→ 连续两次调用真实 `start_new_run(open_class_select=True)` 与 `start_new_run(open_class_select=False)`，验证全字段清零重置与 `rel_m1_copy_aligned_v1` 保留 | **真实业务函数测试（纯 Python）** |
| `test_eval_35`（新增） | 无 | 验证 `_play_card()` 启动 `flying_card` 同帧不扣血，`tick()` 结束后 `_resolve_card_impact()` 扣血并写入 `CARD_IMPACT_RESOLVED` | **真实业务函数测试（纯 Python）** |
| `test_eval_36`（新增） | 无 | 验证多敌人队列中已死亡敌人被 `_step_enemy_turn()` 跳过、存活敌人正常攻击并推进至第 2 回合 | **真实业务函数测试（纯 Python）** |
| `test_eval_37`（新增） | 无 | 验证终局 Boss 层清场经 `_on_wave_cleared()` 触发 `phase=="VICTORY"`、`UI_Banner_Victory` 与单次 `RUN_VICTORY` 事件 | **真实业务函数测试（纯 Python）** |
| `test_eval_38`（新增） | 无 | 验证 `LevelSpec` 玩家/敌人出生点与 `trigger_scene_interaction`（`PROP_DeckStack`/`ACT_EndTurnBell`）驱动运行时状态 | **真实业务函数测试（纯 Python）** |
| `test_eval_39`（新增） | 无 | 验证英雄存活时 `hero_thorns` 反伤击杀最后一名敌人能正确清空波次并进入 `REWARD` | **真实业务函数测试（纯 Python）** |

---

## 二、`tests/test_phase3_playable_slice_eval_harness.py`（39 项）逐项分类清单

### A. 真实业务函数调用测试（21 项 — 纯 Python 运行，非 UE5 实机）
- **核心战斗核与系统业务（`liaozhai_combat_kernel` / `liaozhai_systems`）**：
  - `test_eval_22_to_24`（3 项参数化）：调用 `select_wave1_guaranteed_cards` 与 M1 `RuntimeContentRegistry`
  - `test_eval_26`：调用 `resolve_card_on_target`（木生火 `×1.65` + 灼烧）
  - `test_eval_27`：调用 `resolve_card_on_target`（火弱点 `×1.25`）
  - `test_eval_29`：调用 `resolve_burn_tick`（灼烧致死与 `0.7x` 衰减）
  - `test_eval_32`：调用 `generate_10_layer_act_map` 与 `generate_shop_stock`
  - `test_eval_33`：调用 `apply_damage_to_enemy`（防负血负盾）
- **关卡规划 / 有界修复 / 回滚业务（`level_authoring.py`）**：
  - `test_eval_17`、`test_eval_18`、`test_eval_19`、`test_eval_20`（4 项）：调用 `run_level_authoring_harness` 执行真实规划、修复循环、审批拒绝回滚与 Diff/Trace 账本
- **游戏完整运行时业务（`rift_table_game.py::RiftTableRuntime`，经 `_headless_unreal_shim` 提供 `Vector`/`LinearColor` 值结构体，零业务逻辑 Mock）**：
  - `test_eval_28`、`test_eval_30`、`test_eval_31`、`test_eval_34`、`test_eval_35`、`test_eval_36`、`test_eval_37`、`test_eval_38`、`test_eval_39`（9 项）

### B. 确定性规则校验与故障注入测试（12 项 — 规则引擎校验）
- `test_eval_05` ~ `test_eval_16`：调用 `validate_level_spec` 验证 10 项空间/连通/数值/资产规则及 11 项故障注入拦截。

### C. 纯数据 / 资产完整性 / 源码静态守卫测试（6 项 — 非运行时行为测试）
- `test_eval_01`：`L_LanruoCourtyard_VS.umap` 磁盘存在性与 SHA-256 校验
- `test_eval_02`：`L_RiftTable_Main.umap` 未被覆盖对比
- `test_eval_03`：`ue5_scene_build_report.json` Actor 标签完整性检查
- `test_eval_04`：`init_unreal.py` 源码字符串检查
- `test_eval_21`：`lanruo_level_builder.py` 官方地图保护常量源码检查
- `test_eval_25`：M1 Release 第 1 波敌人配置数据字段校验

---

## 三、UE 5.9 实机验证边界说明

- 以上 39 项 `pytest` 测试**全部在宿主机 Python 3.12 运行，属于纯 Python 自动化测试，不代表 UE 5.9 实机渲染或 Slate 输入事件**。
- 真实 UE 5.9 引擎内实机验证由 `ue5_rift_echoes/Tools/phase3_gui_pie_demo_driver.py` 在真实 D3D12 `UnrealEditor.exe` 中独立执行完成，完整证据见 `artifacts/phase3_1/phase3_1_gui_pie_evidence.json` 及 `artifacts/phase3_1/screenshots/01~04.png`。
- 真人鼠标/键盘手动试玩尚未执行，明确标记为 **`NOT_VERIFIED`**，待用户按 `PLAYER_PLAYTEST_GUIDE.md` 实测。
