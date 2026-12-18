# Phase 13 — 美术方向复兴、技术选型与「荒祠狐魅」资产交付报告

- **项目**：《聊斋志异·五行铸剑》（`D:\Workspace\AegisForge`，Unreal Engine 5.9）
- **基线提交**：`feat/phase3-playable-vertical-slice` @ `4f6f48e`
- **美术方向锁定**：**A+C（传统中国志怪宋代工笔水墨 2D/2.5D 高精度手绘角色 + UE 5.9 2.5D/3D 分层月夜荒祠舞台）**
- **本期唯一核心标杆资产**：原创聊斋志怪普通小怪 **「荒祠狐魅」（Ruined-Shrine Fox Spirit）**（以《聊斋志异》狐鬼题材为灵感原创，不冒充蒲松龄原著既有具名角色）

---

## 1. Stage A 基线与历史优秀资产考古结论

### 1.1 Phase 12.1 视觉退化根因
通过核验 [ScreenShot00154.png](file:///D:/Workspace/AegisForge/ue5_rift_echoes/Saved/Screenshots/WindowsEditor/ScreenShot00154.png)（已归档为同条件 Before 基线 [01_before_wave1_ordinary_combat_p121.png](file:///D:/Workspace/AegisForge/artifacts/phase13/before/01_before_wave1_ordinary_combat_p121.png)）与 `phase12_1_stage_and_rig.py` 源码确认：
1. Phase 12.1 在进场时主动隐藏了原有高精度工笔 2.5D 立绘（`HERO_PAWN`、`ENEMY_SLOT_*`），替换为挂在 `SKM_Manny_Simple`/`SKM_Quinn_Simple` 上的低精度几何块人偶（廉价白/绿塑料质感）。
2. 镜头下压对准灰暗青石板，完全遮蔽了原有高质量月夜深山古刹背景。
3. Phase 12.1 存档的 `artifacts/phase12_1/screenshots/01_normal_attack.png` 实际为编辑器视口截图而非真实 PIE 实机画面；窄视口下波次标题与血条重叠、敌方铭牌与头部重叠，且脚下叠加黄色线框圈。

### 1.2 已抢救并复用的历史高质工笔资产
所有历史高质量宋代工笔水墨资产均完整保留于 `ue5_rift_echoes/RawAssets/TabletopArt/`，并已在 Phase 13 中统一通过半透明工笔材质 `M_Liaozhai_25D_GridAnim` 恢复至实机战斗舞台：
- 主角与原有志怪角色：`T_CHAR_Hero.png`、`T_CHAR_PaintedSkin.png`、`T_CHAR_Jiangshi.png`、`T_CHAR_JudgeLu.png`、`T_CHAR_TreeDemon.png`、`T_CHAR_MirrorDemon.png`、`T_CHAR_BlackMountainBoss.png`
- 深山月夜古刹舞台全景：`T_BG_DeepMountainMist_P11.png`

---

## 2. Stage B 锁定的 2.5D 角色与动画技术路线

| 候选路线 | 结论 | 决策依据 |
|---|---|---|
| 低模 3D Mannequin + GeometryScript | **淘汰** | 已在 Phase 12.1 被实机证伪，破坏传统聊斋工笔审美 |
| 简单 4 帧单行 UV 切换 | **淘汰** | 表现单薄，明确禁止冒充成熟角色动画 |
| Blender / 外部 3D 重建 | **暂不采用** | 本机未安装 Blender，且 2.5D 工笔路线更契合本品审美与 6GB VRAM 预算 |
| **A+B 混合分层 2.5D 多帧方案** | **锁定采用** | **16 帧 4×4（2048×2048）工笔多状态图集 + 物理分层后景大狐尾（60Hz 独立谐波摆动）+ 8 帧 4×2 东方水墨狐火 VFX + 落地水墨接触影 + 半透明 `M_Liaozhai_25D_GridAnim` GPU 着色器** |

### 核心着色器与防瑕疵工艺
- **`/Game/RiftTable/Materials/M_Liaozhai_25D_GridAnim`**：`BLEND_Translucent` + `MSM_Unlit` + 双面渲染；内置子格内缩 UV（`0.003..0.997`）杜绝跨格双线性采样渗色；支持实时 `ColIndex/RowIndex`、`HitFlash`（暖金受击闪白）、低饱和 `AuraTint/AuraIntensity` 与 `AlphaScale` 死亡水墨消散。
- **月白衣袍保护与去白边**：通过边界连通域泛洪抠图（保护月白色衣袖不被误抠穿孔）+ 2 像素边缘 RGB 去白污染 + 透明区预填深墨底色，在深暗月夜古刹背景下实现 **零白边毛刺**。

---

## 3. 「荒祠狐魅」角色美术设定与可用游戏资产清单

### 3.1 角色设定总表（Stage C）
- **原画设定表**：[fox_spirit_concept_sheet.png](file:///D:/Workspace/AegisForge/artifacts/phase13/concept/fox_spirit_concept_sheet.png)（正/侧/背三视图、狡黠与獠牙凶相双表情、裂纹青铜古铃残灯道具特写、6 色色板）
- **锁定色板**：墨黑 `#1A1B1E`、赭红 `#8E352B`、旧金 `#B8965A`、月白 `#DCD8CC`、灰青 `#4B5E66`、狐火青白 `#7AD8C8`（零荧光绿、零现代二次元化）。

### 3.2 生产级 UE 5.9 游戏资产清单

| 资产文件 | 规格 / 帧数 | UE 5.9 资产路径 | 用途与 QA 状态 |
|---|---|---|---|
| `T_FOX_AnimAtlas_4x4.png` | `2048×2048` POT RGBA（4×4 = 16 帧） | `/Game/RiftTable/Textures/Phase13/T_FOX_AnimAtlas_4x4` | Row0 待机×4、Row1 观察蓄力×4、Row2 攻击狐火×4、Row3 受击×2+死亡×2；16/16 暗底审校通过 |
| `T_FOX_SpiritTail.png` | `512×512` POT RGBA | `/Game/RiftTable/Textures/Phase13/T_FOX_SpiritTail` | 独立后景银墨大狐尾分层（60Hz 独立摆动/炸毛/消散） |
| `T_FOX_Portrait.png` | `1024×1024` POT RGBA | `/Game/RiftTable/Textures/Phase13/T_FOX_Portrait` | 独立全身立绘展示资产 |
| `T_VFX_FoxFire_4x2.png` | `2048×1024` POT RGBA（4×2 = 8 帧） | `/Game/RiftTable/Textures/Phase13/T_VFX_FoxFire_4x2` | Row0 狐火彗星飞行×4、Row1 非对称水墨圆相冲击消散×4 |
| `T_VFX_FoxImpactRing.png` | `512×512` POT RGBA | `/Game/RiftTable/Textures/Phase13/T_VFX_FoxImpactRing` | 命中笔触冲击环 |
| `T_CHAR_InkShadow.png` | `512×512` POT RGBA | `/Game/RiftTable/Textures/Phase13/T_CHAR_InkShadow` | 角色落地水墨接触影（消除悬空纸片感） |
| `AMB_P13_RuinedFoxShrine.wav` 等 8 条音频 | 44.1kHz 16-bit WAV（0 削波） | `/Game/RiftTable/Audio/Phase13/*` | 荒祠夜风古钟环境音、待机衣袂轻响、蓄力古铃狐吟、狐火起焰/飞行/命中、受击、死亡 |

- **暗底 16 帧总览质检图**：[fox_spirit_atlas_qa_preview.png](file:///D:/Workspace/AegisForge/artifacts/phase13/concept/fox_spirit_atlas_qa_preview.png)
- **狐火 8 帧 VFX 暗底质检图**：[foxfire_vfx_qa_preview.png](file:///D:/Workspace/AegisForge/artifacts/phase13/concept/foxfire_vfx_qa_preview.png)
- **资产与音频 QA 哈希清单**：[assets_qa_manifest.json](file:///D:/Workspace/AegisForge/artifacts/phase13/assets_qa_manifest.json)、[audio_qa_manifest.json](file:///D:/Workspace/AegisForge/artifacts/phase13/audio_qa_manifest.json)、[ue5_import_manifest.json](file:///D:/Workspace/AegisForge/artifacts/phase13/ue5_import_manifest.json)
