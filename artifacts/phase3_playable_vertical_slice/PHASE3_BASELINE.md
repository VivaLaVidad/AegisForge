# Phase 3 Playable Vertical Slice 基线记录 (`PHASE3_BASELINE.md`)

- **分支**：`feat/phase3-playable-vertical-slice`（派生自 `feat/phase2-m2-ue5-runtime-integration @ 2e8a86a`）
- **当前活跃 M1 Release**：`rel_m1_copy_aligned_v1`（`manifest_sha256 = 8f58cb6b181531e1...`，24 卡 / 5 波 10 妖魔 / 4 奇遇）
- **基线测试状态**：`226 passed`（退出码 `0`）
- **UE 5.9 工程**：`ue5_rift_echoes/RiftEchoes.uproject`（Zero-Compiler，`PythonScriptPlugin` + `AegisForgeTools`）
- **受保护正式地图**：`/Game/RiftTable/Maps/L_RiftTable_Main.umap`（严禁覆盖）
- **本阶段新建可玩垂直切片关卡**：`/Game/RiftTable/Maps/L_LanruoCourtyard_VS.umap`（《聊斋志异·五行铸剑：兰若寺荒庭》）
- **本阶段保护红线**：不修改 `apps/liaozhai_combat_kernel/`、`apps/forge_backend/agents/config_gen_graph.py`、`data/releases/` 历史快照、`data/aegisforge_dev.db`、`RiftEchoes.uproject`、`L_RiftTable_Main.umap`。
