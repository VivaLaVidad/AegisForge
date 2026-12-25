# Phase 5 — 跨游戏 Agent & AIGC 生产能力实证报告

## 1. 跨游戏复用矩阵（游戏 #1 vs 游戏 #2）

本阶段验证了 AegisForge 不再局限于《聊斋志异·五行铸剑》单一卡牌项目，而是能够在**完全不同的游戏类型**（回合制卡牌 Roguelike vs 实时俯视角动作探索 Roguelite）之间复用统一的数据契约、确定性校验器、AIGC 质检管线、不可变 Release 封版与 UE 5.9 自动化导入链路。

| 平台能力层 | 游戏 #1：《聊斋志异·五行铸剑》（回合制卡牌） | 游戏 #2：《夜巡司：百鬼档案》（实时俯视角动作） | 跨游戏复用方式 |
|---|---|---|---|
| **内容 Schema / 数据模型** | `card_catalog.json`、`enemies`、`waves`（回合伤害/护盾/五行/破防） | `action_enemies.json`、`investigation_quest.json`（移速/冷却/弹幕/AoE 半径/线索坐标） | 各自独立 Schema，零硬编码耦合 |
| **确定性规则校验器** | 卡牌费用/数值/词条合法性 + 6 策略 CRN 平衡审计 | `validate_nightwatch_enemy_pack()`（移速区间、攻击冷却下限、血量/攻击边界、原型白名单） | 同构确定性校验门禁 + 故障注入探针 |
| **AIGC 资产处理与 QA** | `T_BG_BlackMountainShrine`（2048×1024 POT 章节背景）+ `T_CHAR_MirrorDemon` | `T_NW_LanternWraith`（1024×1024 POT RGBA 抠图 + 边界渗漏/前景占比质检） | 直接复用 `apps/forge_backend/services/aigc_sprite_pipeline.py` |
| **不可变 Release 封版** | `data/releases/snapshots/rel_p4c_mirror_demon_v1`（SHA-256 Manifest） | `data/nightwatch_releases/snapshots/nw_rel_v1_lantern_wraith`（SHA-256 Manifest） | 直接复用 `cross_game_pipeline.py` 不可变快照与指针原子切换模式 |
| **UE 5.9 自动化资产导入** | `T_BG_BlackMountainShrine.uasset` + `MI_BG_BlackMountainShrine.uasset` | `T_NW_LanternWraith.uasset` + `MI_NW_LanternWraith.uasset` + `L_NightWatch_Alley.umap` | 共用 `ue5_rift_echoes/Tools/phase5_import_assets_and_build_nightwatch_map.py`（`AssetImportTask` + `MaterialInstanceConstant`） |
| **UE 5.9 实机 PIE 验收** | `L_LanruoCourtyard_VS` / `RiftTableGameMode` | `L_NightWatch_Alley` / `NightWatchGameMode` | 共用 `UnrealEditor.exe` D3D12 事件驱动 `Shot showui` 验收范式 |

## 2. 真实实测效率与质量门禁指标

所有数值均来自 `python -m apps.forge_backend.agents.cross_game_pipeline` 的真实端到端运行落盘结果（`data/phase5_cross_game_production_metrics.json`，UTC `2026-12-17T11:59:02.195956Z`），**无任何编造的“提效百分比”**：

| 实测项 | 真实测量值 | 说明 |
|---|---|---|
| 游戏 #1 章节背景处理耗时（`game1_backdrop_processing_ms`） | `858.92 ms` | Nano Banana 原图缩放至 2048×1024 POT + SHA-256 计算 |
| 游戏 #2 内容包校验 + AIGC 抠图质检 + Release 封版耗时（`game2_pack_validation_qa_and_seal_ms`） | `1320.83 ms` | 含 3 种敌人 Schema 校验、故障探针验证、1024×1024 RGBA 抠图 QA、SHA-256 快照封版 |
| 跨游戏管线总耗时（`total_pipeline_ms`） | `2179.77 ms` | 单次运行同时产出游戏 #1 与游戏 #2 的可导入交付物 |
| 合法内容包校验通过率（`validator_valid_pass_rate`） | `3/3 (100%)` | `nw_wraith_chaser`、`nw_lantern_ranged`、`nw_boss_lantern_wraith` 全部通过 |
| 恶意/失衡参数故障探针拦截（`validator_fault_probe_intercepted`） | `true` | 成功拦截 `MOVE_SPEED_OUT_OF_RANGE:999.0` 与 `ATTACK_COOLDOWN_TOO_FAST:0.1` |
| 原创 AIGC 资产 QA 通过率（`aigc_qa_pass_rate`） | `2/2 (100%)` | `T_BG_BlackMountainShrine`（POT=true）与 `T_NW_LanternWraith`（`border_leak_ratio=0.0`, `foreground_ratio=0.2208`）全部通过 |

## 3. 自动化测试与回归证据

- 专项测试文件：`tests/test_phase5_nightwatch_and_cross_game.py`
- 联合回归命令：`python -m pytest tests/test_phase5_nightwatch_and_cross_game.py tests/test_phase4c_vertical_slice_and_aigc_pack.py tests/test_phase4b_tutorial_rebalance_and_dynamic_hud.py -v --tb=short`
- 结果：**`21 passed, 0 failed, 0 skipped`（0.75s）**
- 覆盖要点：
  1. 跨游戏校验器合法通过与越界参数拦截；
  2. `nw_rel_v1_lantern_wraith` 不可变 Release SHA-256 与文件完整性核验；
  3. 游戏 #2 独立运行态核心逻辑（移动、近战斩击、闪避无敌帧、镇魂灯诀技能、3 线索触发区域 Boss、二阶段 AoE 预警与胜利/失败重开）；
  4. 游戏 #1 Phase 4D 新增规则（黑山幽冥殿波次背景切换、血月领域回血规则、八卦护盾/镜妖法阵常驻特效）；
  5. UE 5.9 资产落盘校验（`MI_BG_BlackMountainShrine.uasset`、`MI_NW_LanternWraith.uasset`、`L_NightWatch_Alley.umap`）。

## 4. 诚实边界说明

- **LLM 接入状态**：本阶段仍保持零外部付费 LLM API 依赖，使用确定性 Agent 管线编排 + 真实 Nano Banana 图像生成（本地产物经 `aigc_sprite_pipeline.py` 后处理并导入 UE 5.9）。
- **人工对比基线**：`data/phase5_cross_game_production_metrics.json` 明确标注 `No fabricated % time-saving claim`，仅报告真实测得的管线执行墙钟耗时与拦截率。
