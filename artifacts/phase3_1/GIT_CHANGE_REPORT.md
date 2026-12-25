# AegisForge Phase 3.1 Git 变更与保护边界审计报告 (`GIT_CHANGE_REPORT.md`)

- **分支**：`feat/phase3-playable-vertical-slice`
- **Phase 3.1 基线 HEAD**：`f94b5d2e650edf82f1b277ed178272a7bef9f581`
- **提交纪律**：全程未使用 `git reset`、`git rebase`、`git push --force`，未删除或改写任何历史提交，未修改任何原始审计证据。

---

## 一、Phase 3.1 原子提交清单

| 顺序 | 提交短 SHA | 提交信息 | 涉及文件 |
|---|---|---|---|
| 1 | `d96417a` | `docs(audit): archive unmodified Phase 3 independent audit report` | `artifacts/phase3_playable_vertical_slice/INDEPENDENT_AUDIT_REPORT.md`（原样入库，SHA-256 `a5ae06a45f0d0b8f1ab032108b6d185a9e5befbfa5e5269afd9be6e7f515113d` 零改动） |
| 2 | `61c0739` | `feat(game): close enemy turn, defeat/victory, restart and LevelSpec runtime wiring` | `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/_headless_unreal_shim.py`（新增）、`ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/rift_table_game.py` |
| 3 | `05c4819` | `test(game): replace arithmetic eval tests with real RiftTableRuntime business tests` | `tests/test_phase3_playable_slice_eval_harness.py` |
| 4 | 本提交 | `fix(pie): make GUI PIE driver event-driven and record Phase 3.1 closure evidence` | `ue5_rift_echoes/Tools/phase3_gui_pie_demo_driver.py`、`artifacts/phase3_1/*`（含本报告、基线计划、实施报告、测试覆盖审计、真人试玩指南、PIE 证据 JSON 与 4 张纯 UE GPU 实机截图） |

---

## 二、受保护路径零变更核验

执行 `git diff f94b5d2..HEAD` 核验以下全部受保护路径，差异均为 **`0` 行**：
- `apps/liaozhai_combat_kernel/`：`0` 行差异
- `apps/forge_backend/agents/config_gen_graph.py`：`0` 行差异
- `data/releases/`：`0` 行差异
- `data/canonical/`：`0` 行差异
- `ue5_rift_echoes/RiftEchoes.uproject`：`0` 行差异
- `ue5_rift_echoes/Content/RiftTable/Maps/L_RiftTable_Main.umap`：`0` 行差异
- `artifacts/phase3_playable_vertical_slice/`（原 Phase 3 全部历史交付物）：`0` 行差异（仅原样归档未修改的 `INDEPENDENT_AUDIT_REPORT.md`）
- `data/aegisforge_dev.db`：`172,032 bytes`，`LastWriteTime = 2026/12/13 15:27:56`（未触碰）
- `ue5_rift_echoes/Config/DefaultEngine.ini`：已清理 UE 5.9 运行时自动追加的临时 AndroidFileServer Token，`0` 行差异

---

## 三、全量回归测试验收记录

- **命令**：`python -m pytest tests/ -v --tb=short`
- **退出码**：`0`
- **结果**：**`265 passed, 0 failed, 0 skipped`**（耗时 `134.98s`；较 Phase 3 基线 `260 passed` 新增 5 项真实 `RiftTableRuntime` 业务闭环测试，并彻底重写原 4 项局部算术测试 `test_eval_28/30/31/34`）
