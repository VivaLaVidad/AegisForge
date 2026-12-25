# Phase 11 — 产品级实机验收报告（Product Acceptance Report）

- **最终裁决**：**`PASS WITH LIMITATIONS`**
- **执行日期**：2026-12-18
- **引擎版本**：Unreal Engine `5.9.0-61469031+++UE5+Release-5.9`（D3D12 GUI PIE）
- **真人试玩状态**：`HUMAN_PLAYTESTED = NOT_VERIFIED`（`human_playtest_performed: false`）

---

## 1. UE 5.9 D3D12 GUI PIE 实机验收证据

通过 `ue5_rift_echoes/Tools/phase11_asset_integration_pie_verifier.py` 在 `/Game/RiftTable/Maps/L_LanruoCourtyard_VS` 实机运行（`UE5_PIE_EXIT=0`），证据落盘于 `artifacts/phase11/phase11_runtime_acceptance_evidence.json`：

- **验收状态**：`PASSED`
- **运行时长**：`7.8s`（125 帧采样）
- **实机性能**：平均 **42.6 FPS**（`avg_frame_ms = 23.47 ms`，最低 8.0 FPS 发生在波次切换加载瞬间）
- **关键里程碑**：
  1. `orig_deep_mountain_and_animated_hero_treedemon`：`hero_frames_seen: [1]`（斩击帧）、`treedemon_frames_seen: [0]`（待机帧），同时舞台背景切换为全新原创《深山妖境》。
  2. `boss_phase2_anim_frame_transform_verified`：`boss_enraged: true`、`boss_frames_seen: [3, 2]`（受击 → 二阶段血月妖化形态变身）、`hero_frames_seen: [2]`（八卦盾防帧）。
  3. `pipeline_contracts_marked_runtime_verified: true`：4 个正式生产资产全部自动推进至 `RUNTIME_VERIFIED`。

### 实机 GPU 截图
1. `artifacts/phase11/screenshots/01_p11_deep_mountain_orig_and_animated_chars.png`：第 3 波全新原创《深山妖境》背景 + 3D 白袍道剑天师斩击帧与千年树妖实机渲染。
2. `artifacts/phase11/screenshots/02_p11_boss_phase2_transformed_anim.png`：第 5 波黑山老妖半血触发二阶段狂暴变身（血月举锤妖化帧）实机渲染。

---

## 2. 自动化回归测试结果

执行 `python -m pytest tests/test_phase11_ai_asset_pipeline_and_anim.py tests/test_phase10_visual_vfx_and_audio.py tests/test_phase9_wuxing_product_refinement.py tests/test_phase4c_vertical_slice_and_aigc_pack.py tests/test_phase4b_tutorial_rebalance_and_dynamic_hud.py -v --tb=short`：

- **结果**：**`30 passed in 0.78s`**（0 failed, 0 skipped）
- 其中 Phase 11 专属测试 **4/4 PASSED**：
  - `test_p11_01_asset_pipeline_state_machine_contracts_and_failure_probe`
  - `test_p11_02_3d_character_4frame_animation_state_machine_transitions`
  - `test_p11_03_ue5_sprite_sheet_master_and_animated_materials_on_disk`
  - `test_p11_04_phase11_pie_evidence_and_runtime_verified_contracts`

---

## 3. 已知局限与后续改进（诚实披露）

1. **HD-2.5D 序列帧 vs 全 3D 骨骼模型**：受限于本地无 Blender 环境且需保持宋代工笔水墨风格统一，本阶段角色动画为 UE 5.9 原生 `M_HD25D_SpriteSheet` 4 帧 UV 动画材质（挂载于 3D 舞台 `StaticMeshActor`），并非 3D Skeletal Mesh + Skeleton + AnimBP。
2. **奥义过场横幅遮挡**：实机截图中波次开场/BOSS 狂暴瞬间的 2D 奥义横幅（`ultimate_cutin`）在持续期间会部分遮挡中部 3D 角色，后续可优化横幅透明度与出现位置（如移至顶部或缩短驻留时间）。
3. **真人试玩待完成**：本阶段所有实机验收均由自动化 D3D12 GUI PIE 驱动，尚未录入真人完整对局试玩反馈。
4. **其余普通杂兵帧表**：本阶段优先完成了主角、千年树妖（精英）、黑山老妖（终局 BOSS）三套核心角色的 4 帧动画图集，其余次要敌人仍沿用单帧高清立绘，后续可按同一 `phase11_asset_pipeline.py` 流水线批量补齐。
