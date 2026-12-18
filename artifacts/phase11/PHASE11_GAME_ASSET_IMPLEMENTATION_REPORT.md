# Phase 11 — 游戏资产制作与 UE5.9 实机接入报告（Game Asset Implementation Report）

- **项目**：AegisForge — Game #1《聊斋志异·五行铸剑》
- **引擎**：Unreal Engine `5.9.0-61469031+++UE5+Release-5.9`
- **目标地图**：`/Game/RiftTable/Maps/L_LanruoCourtyard_VS`

---

## 1. Stage 0 技术路线决策（诚实基线）

Stage 0 只读审计确认：
- 本机未安装 Blender；
- 工程内 `Content/Characters/Mannequins/` 仅为科幻机器人白模（Manny/Quinn），与《聊斋志异·五行铸剑》宋代工笔水墨暗黑志怪美术定位不兼容；
- 游戏核心舞台为 3D 八卦铸剑台 + HD-2.5D 工笔水墨立体角色棋子。

因此 Phase 11 确立**真实、统一、可编译的 UE 5.9 资产升级方案**：
1. 以 Nano Banana 重新原创绘制 16:9 宋代工笔水墨《深山妖境》场景原画，替换 Phase 9 的调色复用版本；
2. 制作主角、千年树妖姥姥、黑山老妖（含二阶段血月妖化）三套 4×1 动作序列帧图集；
3. 在 UE 5.9 中编译原生 Masked UV 切帧母材质 `M_HD25D_SpriteSheet`，并通过运行时 `MaterialInstanceDynamic`（`FrameIndex` / `NumFrames`）直接驱动 3D 舞台角色 Actor 实时切换动作帧。

---

## 2. UE 5.9 编译材质与导入资产清单

由 `ue5_rift_echoes/Tools/phase11_import_anim_sheets_and_env.py` 通过 `UnrealEditor-Cmd.exe -AllowCommandletRendering`（`EXIT=0`）完成导入与编译：

| UE 5.9 资产路径 | 类型 | 作用 |
|---|---|---|
| `/Game/RiftTable/Materials/M_HD25D_SpriteSheet` | `Material` (`BLEND_MASKED`) | 4×1 UV 切帧母材质：`U = (TexCoord.U + FrameIndex) / NumFrames`，支持 Alpha Mask 抠图 |
| `/Game/RiftTable/Textures/T_BG_DeepMountainMist` | `Texture2D` (2048×1024) | 全新原创《深山妖境》宋代工笔水墨远山竹林云雾原画 |
| `/Game/RiftTable/Materials/MI_BG_DeepMountainMist` | `MaterialInstanceConstant` | 绑定全新 `T_BG_DeepMountainMist`，于第 3 波自动切换至舞台背景 |
| `/Game/RiftTable/Textures/T_CHAR_Hero_AnimSheet` | `Texture2D` (2048×512) | 主角「道剑天师」4 帧动作表（0=待机 / 1=挥剑斩击 / 2=八卦盾防 / 3=受击后仰） |
| `/Game/RiftTable/Materials/MI_CHAR_Hero_Anim` | `MaterialInstanceConstant` | 主角 4 帧动态材质实例 |
| `/Game/RiftTable/Textures/T_CHAR_TreeDemon_AnimSheet` | `Texture2D` (2048×512) | 精英「千年树妖姥姥」4 帧动作表（0=待机 / 1=藤蔓施法 / 2=受击 / 3=倒地败亡） |
| `/Game/RiftTable/Materials/MI_CHAR_TreeDemon_Anim` | `MaterialInstanceConstant` | 千年树妖 4 帧动态材质实例 |
| `/Game/RiftTable/Textures/T_CHAR_BlackMountain_AnimSheet` | `Texture2D` (2048×512) | 终局 BOSS「黑山老妖」4 帧动作表（0=一阶段待机 / 1=战锤重砸 / 2=二阶段血月狂暴变身 / 3=受击） |
| `/Game/RiftTable/Materials/MI_CHAR_BlackMountain_Anim` | `MaterialInstanceConstant` | 黑山老妖 4 帧动态材质实例 |

---

## 3. 运行时 3D 角色动画状态机接入

在 `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/rift_table_game.py` 中新增：
- `self.anim_mid_cache` 与 `self.anim_state_telemetry`：缓存每个 3D 角色 `StaticMeshComponent` 的 `MaterialInstanceDynamic` 实例并记录帧状态跃迁；
- `_bind_or_set_anim_frame()`：自动将 `MI_CHAR_*_Anim` 绑定为 3D 角色动态材质实例，实时写入标量参数 `FrameIndex` 与 `NumFrames=4.0`；
- `_update_phase11_3d_char_animations()`：在 `RiftTableRuntime.tick()` 每帧驱动三名核心角色状态机：
  - **主角**：`hero_recoil > 0.15` → 帧 3（受击）；`hero_dash` / `hero_anim_timer > 0` → 帧 1（挥剑）；`hero_shield > 0` → 帧 2（八卦盾防）；否则帧 0（待机）。
  - **千年树妖**：`hp <= 0` → 帧 3（死亡）；`recoil > 0.15` → 帧 2（受击）；`lunge > 0.2` → 帧 1（施法）；否则帧 0（待机）。
  - **黑山老妖**：`recoil > 0.15` → 帧 3（受击）；`lunge > 0.2` → 帧 1（战锤重击）；`boss_enraged == True` → 帧 2（二阶段血月妖化变身）；否则帧 0（一阶段待机）。
