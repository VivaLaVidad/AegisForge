# AegisForge Phase 4B.1 Git 与保护边界变更报告 (`PHASE4B_GIT_CHANGE_REPORT.md`)

- **分支**：`feat/phase3-playable-vertical-slice`
- **审计起始基线**：`a8bb2f45b487ee7c8a6a70089922bdeea91c1413`
- **本轮改动文件**：
  - `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/rift_table_game.py`（熔炼平衡/预览弹窗、行囊满血拒服守卫、地图只读标注、画皮蓄力与纸人冥纸机制）
  - `tests/test_phase4b_tutorial_rebalance_and_dynamic_hud.py`（扩充至 13 项专项防回归测试）
  - `ue5_rift_echoes/Tools/phase4b_gui_pie_verifier.py`（扩充至 12 项 UE 5.9 GUI PIE 里程碑）
  - `artifacts/phase4/phase4b/phase4b_gui_pie_evidence.json` & `six_policy_crn_results.json`（更新实测证据）
  - `artifacts/phase4/PHASE4B_IMPLEMENTATION_REPORT.md`、`PHASE4B_TEST_EVIDENCE.md`、`PHASE4B_GIT_CHANGE_REPORT.md`（仅维护此 3 份限定报告）

## 受保护路径审计（全部 `DIFF=0`）
- `apps/liaozhai_combat_kernel/`：`DIFF=0`
- `apps/forge_backend/agents/config_gen_graph.py`：`DIFF=0`
- `data/releases/snapshots/rel_m1_baseline_v0/` & `rel_m1_copy_aligned_v1/` & `data/releases/active_release.json`：`DIFF=0`
- `data/canonical/`：`DIFF=0`
- `ue5_rift_echoes/RiftEchoes.uproject` & `ue5_rift_echoes/Content/RiftTable/Maps/L_RiftTable_Main.umap`：`DIFF=0`
- `data/aegisforge_dev.db`：未修改（mtime `2026-12-13 15:27:56`）
- **未强行覆盖用户工作区文件**：`ue5_rift_echoes/Config/DefaultEngine.ini`、`ue5_rift_echoes/Content/RiftTable/Maps/L_LanruoCourtyard_VS.umap` 保持原状未纳入提交。
