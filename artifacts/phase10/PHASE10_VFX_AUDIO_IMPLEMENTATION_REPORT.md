# Phase 10 — 五行战斗 VFX、动态音频系统与性能遥测报告

## 1. 五行差异化 VFX 与玄土荆棘反击实现

在 `rift_table_game.py` 的 `RiftTableHUD.receive_draw_hud` 中彻底替换了旧版共用 `VFX_SlashWoodWater`/`VFX_SlashMetal` 的同质化表现：
- **五行独立几何+贴图双层合成**：分别绘制金系三道冷金剑气、木系青藤墨叶、水系同心月白波纹、火系朱砂熔金扇形爆燃、土系赭石地裂碎岩，并叠加平滑淡入淡出生命周期曲线（`min(1, prog*4.5) * (1-prog)^0.75`）。
- **玄土荆棘定向反击 VFX（`earth_thorns_vfx`）**：当 `PHASE9_EARTH_THORNS_PROC`（护盾 `>= 8` 打出土牌）触发时，从主角八卦护盾向目标妖魔发射定向玄黄岩刺冲击线与岩甲破片，不改动任何既有数值与战斗规则。

## 2. 事件驱动动态音频系统

- `_load_phase10_audio_assets()` 启动自动装载全部 12 项 Phase 9/10 新增 SoundWave（合计 22 项）。
- `_play_element_sfx(elem)` 将五行攻击精确路由至 5 项独立元素音效；敌人破盾自动触发 `SFX_ShieldBreak`。
- `_switch_bgm_state(state_key)` 按战斗状态自动切换：`NORMAL` → `BGM_LanruoTemple`、`ELITE`（第 3 波深山妖境）→ `BGM_EliteCombat` + `AMB_DeepMountainWind`、`BOSS_P2` → `BGM_BossPhase2`。
- 所有实机音频触发实时写入 `audio_event_log` 供自动化与 PIE 验收核对。

## 3. UE 5.9 D3D12 实机性能遥测（无编造数据）

来自 `artifacts/phase10/phase10_visual_audio_pie_evidence.json`（UE `5.9.0-61469031+++UE5+Release-5.9`，1280×720 D3D12 窗口 PIE，68 帧采样）：
- **平均 FPS**：`37.1 FPS`（`avg_frame_ms = 26.96 ms`）
- **最低 FPS**：`8.0 FPS`（`max_frame_ms = 125.0 ms`，实机截屏左上角可见首次加载时 UE 5.9 正在后台编译/流送 `正在准备100个纹理/Niagara系统`，造成冷启动单帧尖峰）
- **未完成项目**：1) 尚未在编辑器中新建独立 Niagara `NS_Element_*` 粒子资产替代 HUD 2D 叠层；2) 音频平滑交叉淡入淡出（Crossfade）当前为事件切换播放，尚未接入 MetaSounds 混音总线。
