# Phase 4B 新手教程验收报告 (`TUTORIAL_VERIFICATION_REPORT.md`)

## 1. 教程状态机与持久化实现
- 核心控制器：`ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/tutorial_controller.py`
  - 状态枚举：`TutorialStatus` (`NOT_STARTED / IN_PROGRESS / COMPLETED / SKIPPED`)
  - 6 阶段递进：`T0_INTRO -> T1_ATTACK -> T2_DEFEND -> T3_COMBAT_LOOP -> T4_WUXING_SHENG -> T5_SOLO_ENCOUNTER`
  - 持久化路径：`Saved/AegisForge/tutorial_progress.json`（原子写入 `.tmp -> os.replace`，支持 `AEGISFORGE_TUTORIAL_PROGRESS_PATH` 测试隔离；损坏 JSON 自动安全回退至 `NOT_STARTED` 不崩溃）
  - 最小化 HUD 显隐：`T0–T4` 隐藏连击倍率、遗物栏、八卦换牌、五行转象、八卦阵与研发按钮，仅保留顶栏基础属性、Release 溯源标签、右上角「跳过教程 [F8]」、非遮挡教学横幅与手牌/结束回合按钮。

## 2. 10 项教程验收矩阵

| # | 验收项 | 自动化测试 (`UNIT_TESTED / INTEGRATION_TESTED`) | 覆盖用例 |
|---|---|---|---|
| 1 | 首次启动默认进入 `T0_INTRO` 并隐藏非必要 HUD | PASS | `test_p4b_tutorial_01_first_boot_enters_t0_and_hides_non_essential_ui` |
| 2 | `T0 -> T1 -> T2 -> T3 -> T4 -> T5 -> COMPLETED` 严格按顺序推进 | PASS | `test_p4b_tutorial_02_exact_stage_progression_t0_through_t5_to_completed` |
| 3 | T1/T2 关键步防呆（未攻击/未举盾时禁止误点结束回合，0 能量不死锁） | PASS | `test_p4b_tutorial_02_exact_stage_progression_t0_through_t5_to_completed` |
| 4 | T2 护盾在敌方回合真实吸收攻击并推进至 T3 | PASS | `test_p4b_tutorial_02_exact_stage_progression_t0_through_t5_to_completed` |
| 5 | T4 先木后火真实触发 `SHENG ×1.65`（记录 `T4_SHENG_TRIGGERED`） | PASS | `test_p4b_tutorial_02_exact_stage_progression_t0_through_t5_to_completed` |
| 6 | 右上角 / `[F8]` 跳过教程立即进入 `CLASS_SELECT` 并落盘 `SKIPPED` | PASS | `test_p4b_tutorial_03_skip_and_relaunch_persistence` |
| 7 | 完成后落盘 `COMPLETED`，重启游戏不再重复强制进教程 | PASS | `test_p4b_tutorial_03_skip_and_relaunch_persistence` |
| 8 | 选职业界面支持「重温新手教程 (T0-T5)」重新从 T0 开始 | PASS | `test_p4b_tutorial_03_skip_and_relaunch_persistence` |
| 9 | 进度 JSON 损坏时安全恢复至 T0，不崩溃 | PASS | `test_p4b_tutorial_04_corrupt_progress_json_recovers_safely_and_defeat_retries` |
| 10 | 教程中英雄阵亡触发 `stage_defeated=True`，按 `[R]` 仅重置当前教学关不覆盖 Release | PASS | `test_p4b_tutorial_04_corrupt_progress_json_recovers_safely_and_defeat_retries` |

> UE 5.9 D3D12 GUI PIE 实机截图与事件证据见 `UE5_PIE_VERIFICATION_REPORT.md`；真人手动试玩结论待项目所有者实机体验后补充（`HUMAN_PLAYTESTED = NOT_VERIFIED`）。
