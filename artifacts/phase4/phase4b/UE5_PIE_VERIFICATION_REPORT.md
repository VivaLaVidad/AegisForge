# Phase 4B UE 5.9 实机 GUI PIE 验收报告 (`UE5_PIE_VERIFICATION_REPORT.md`)

> **验证级别标注**：`UE5_PIE_VERIFIED`（自动事件驱动实机验证，**非** `HUMAN_PLAYTESTED`；真人试玩仍为 `NOT_VERIFIED`）。

## 1. 实机运行环境与证据文件
- **引擎版本**：`Unreal Engine 5.9.0-61469031+++UE5+Release-5.9`（D3D12 GUI `UnrealEditor.exe`）
- **验证地图**：`/Game/RiftTable/Maps/L_LanruoCourtyard_VS`
- **驱动脚本**：`ue5_rift_echoes/Tools/phase4b_gui_pie_verifier.py`
- **原始证据 JSON**：`artifacts/phase4/phase4b/phase4b_gui_pie_evidence.json`
- **PIE 落盘教程进度文件**：`artifacts/phase4/phase4b/pie_isolated_tutorial_progress.json`（`status=COMPLETED`，6/6 阶段完整落盘）
- **截图来源**：100% 纯 UE 5.9 GPU 后缓冲 `Shot showui`（严禁桌面截屏），全部 6 张 PNG 均经人工视觉逐像素复核。

## 2. 里程碑实机验收表

| 里程碑 | 实机结果 | 关键实证 |
|---|---|---|
| `release_p4b_loaded` | **PASS** | `rel_p4_core_rebalance_v1`，`manifest_sha256=1c155208...`，`card_count=24`，`load_ok=true` |
| `first_boot_t0_minimal_hud` | **PASS** | 首次进入 `T0_INTRO`，隐藏连击/遗物/换牌/转行/牌堆/八卦阵，右上角显示「跳过教程 [F8]」 |
| `dynamic_card_overlay_verified` | **PASS** | `CARD_EmberSlash` 渲染 `攻7`（无盾、无 `×2`）；`CARD_ClockShield` 渲染 `盾8`（无攻） |
| `t1_attack_and_energy` | **PASS** | 打出 `CARD_BronzeArc`，能量 `3->2`，推进至 `T2_DEFEND` |
| `t2_defend_and_enemy_block` | **PASS** | 打出 `厚土金钟罩` (+8 盾)，敌方回合真实吸收 5 伤，推进至 `T3_COMBAT_LOOP` |
| `t4_wuxing_sheng_x165` | **PASS** | 先木后火真实触发 `reaction_kind="SHENG"`，`burn_stacks=5`，击杀 `藤影画皮` |
| `t5_completed_to_class_select` | **PASS** | 完成 T5 后落盘 `COMPLETED` 并切至 `CLASS_SELECT`（含「重温新手教程 (T0-T5)」按钮） |
| `full_mode_wave1_combat` | **PASS** | 选剑修进第 1 波（`40/30` HP、无免费木印），`离火焚天斩` 真实命中 `40->30` |
| `defeat_and_clean_restart` | **PASS** | 阵亡进入 `DEFEAT`，重开回 `CLASS_SELECT` 且保持 `rel_p4_core_rebalance_v1` |
| `tutorial_persistence_verified` | **PARTIAL (见说明)** | UE5 PIE 已真实落盘 `pie_isolated_tutorial_progress.json` (`COMPLETED`)；驱动最后一步因调用旧方法名 `should_enter_tutorial()` 触发超时，跨重启不重复进教程由 `test_p4b_tutorial_03_skip_and_relaunch_persistence` 覆盖并通过 |

## 3. 人工视觉复核截图清单 (`artifacts/phase4/phase4b/screenshots/`)
1. `01_t0_intro_minimal_hud.png`：T0 首屏极简 HUD、不透明深漆动态卡面（`庚金裂空剑 攻6`、`厚土金钟罩 盾8`，旧烘焙 `×2` 100% 覆盖无透字）。
2. `02_t2_defend_shield_overlay.png`：T1 斩击特效与 T2「▼ 点此展开护盾 ▼」高亮提示。
3. `03_t4_wuxing_sheng_setup.png`：T4 五行相生教学横幅与 `藤影画皮 24/24`。
4. `04_t4_wuxing_sheng_resolved.png`：木生火 `×1.65` 爆燃特效及 T5 独立考核 5 牌界面。
5. `05_class_select_after_tutorial.png`：三流派 + 0–5 劫难 + 右下角「重温新手教程 (T0-T5)」入口。
6. `06_full_mode_wave1_rebalanced.png`：正式模式第 1 波（`画皮恶鬼 30/40`、`阴司纸人童 30/30`、`连击倍率 ×1.06`、4 张手牌全部 100% 动态 Release 文本）。
