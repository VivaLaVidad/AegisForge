# Phase 9 — Git 变更与保护边界审计报告

## 1. 修改与新增文件清单（仅限《五行铸剑》与 Phase 9 交付物）

- **核心游戏源码修改**：
  - `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/rift_table_game.py`（重做卡牌与悬停 Tooltip 排版、隐藏开发信息至 `F12`、右上工具栏重排、隐藏战斗中卡通宝箱、土系玄土荆棘闭环、修复 `SPRING` 节点列表型 `bag_items`、接入 3 章节背景切换）
- **AI Balance Analyst 与资产生产**：
  - `apps/forge_backend/agents/phase9_wuxing_balance_analyst.py`
  - `data/phase9_balance_analyst_evidence.json`
  - `data/releases/snapshots/rel_p9_premium_v1/`（新增独立不可变快照）
- **UE 5.9 新增资产与工具**：
  - `ue5_rift_echoes/RawAssets/TabletopArt/T_BG_DeepMountainMist.png`
  - `ue5_rift_echoes/RawAssets/TabletopAudio/`（6 项 WAV）
  - `ue5_rift_echoes/Content/RiftTable/Textures/T_BG_DeepMountainMist.uasset`
  - `ue5_rift_echoes/Content/RiftTable/Materials/MI_BG_DeepMountainMist.uasset`
  - `ue5_rift_echoes/Content/RiftTable/Audio/`（6 项新 SoundWave `.uasset`）
  - `ue5_rift_echoes/Tools/phase9_import_wuxing_assets.py`
  - `ue5_rift_echoes/Tools/phase9_wuxing_gui_pie_verifier.py`
- **新增测试与 3 份报告**：
  - `tests/test_phase9_wuxing_product_refinement.py`
  - `artifacts/phase9/`（3 份报告 + PIE 证据 JSON + 2 张纯 GPU 实机截屏）

## 2. 受保护红线核验（全部 `DIFF=0`）

- `apps/liaozhai_combat_kernel/`：`DIFF=0`
- `apps/forge_backend/agents/config_gen_graph.py`：`DIFF=0`
- `data/releases/active_release.json`：`DIFF=0`（保持 `rel_m1_copy_aligned_v1`）
- `data/canonical/`：`DIFF=0`
- `data/aegisforge_dev.db`：mtime `2026-12-13 15:27:56` 未变动
- `ue5_rift_echoes/RiftEchoes.uproject`：`DIFF=0`
- 历史既有 4 项用户本地未提交修改（`DefaultEngine.ini`、`L_LanruoCourtyard_VS.umap`、`L_RiftTable_Main.umap`、`pie_isolated_skip_check.json`）：严格原样保留未覆盖。
