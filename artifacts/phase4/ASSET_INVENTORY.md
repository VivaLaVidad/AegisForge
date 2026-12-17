# 《聊斋志异·五行铸剑》全量内容与 UE5 资产审计清单 (`ASSET_INVENTORY.md`)

> **审计方法**：全量扫描 `D:\Workspace\AegisForge\ue5_rift_echoes\Content\`（共 `388` 个 `.uasset`/`.umap`）与 `data/canonical/*.json`，并与 `rift_table_game.py`、`rift_table_builder.py`、`lanruo_level_builder.py`、`level_authoring.py` 做真实引用交叉核验。严格区分 **独立原生成（AIGC）**、**程序化生成/合成**、**复用/换色**、**第三方素材**、**占位/过时** 与 **死资产（运行时无法触发）**。

---

## 一、内容与 UE5 资产全景统计表

| 资产类别 | 磁盘总数 | 运行时真实触发数 | 独立原创 AIGC | 程序化生成/合成 | 复用/换色/外部素材 | 占位 / 死资产 / 缺失 | 关键问题实证 |
|---|---:|---:|---:|---:|---:|---:|---|
| **游戏地图 (`.umap`)** | 3 | 1（当前切片） | 0 | 2 (`L_RiftTable_Main`, `L_LanruoCourtyard_VS`) | 0 | 1 (`L_CopperForge_5x7` 旧铜炉线) | 全 10 层 5 波共享 1 张地图；无不同关卡场景变体 |
| **场景背景 & 桌垫纹理** | 3 | 2 (`Backdrop`, `Playmat`) | 2 (`T_Liaozhai_Backdrop`, `T_Liaozhai_Playmat`) | 1 (`T_TablePlaymat` 旧版) | 0 | 缺少 4 个主题场景背景（十王殿/古槐林/鬼市/黑山殿） | 5 波切换场景名，背景与灯光完全不变 |
| **角色 & 敌人立绘** | 6 纹理 + 6 材质 | 6 | 6（Nano Banana 工笔立绘：`Hero`, `PaintedSkin`, `Jiangshi`, `JudgeLu`, `TreeDemon`, `BlackMountainBoss`） | 0 | **50% 妖魔复用立绘**（10 妖魔共用 5 张敌图） | 缺失独立立绘：`阴司纸人童`借用僵尸图、`赤面画皮卒`/`画皮鬼将`复用画皮、`寒江判官`复用陆判、`幽冥树妖王`复用树妖 | 换名换色严重，视觉辨识度不足 |
| **卡牌视觉纹理 & 材质** | 31 纹理 + 24 材质 + 1 牌背 | 24 纹理（Canvas 绘制） | 0 | **24 张官方卡图全由 Pillow 矢量+烘焙文字生成** (`card_art_renderer.py`) | 0 | **7 张占位卡图**（`T_CARD_AIGC_0..3`, `T_CARD_FUSE_0..2`）+ **23 个 `MI_CARD_*` 材质运行时未引用** | **卡牌图片烘焙文字残留旧版 `×2`**，与 M1 运行时 `×1.65` 冲突；非真正 AIGC 插画 |
| **战斗攻击/防御 VFX 纹理** | 4 纹理 + 4 材质 | 4 | 4（Nano Banana：`BaguaShield`, `SlashMetal`, `SlashFire`, `SlashWoodWater`） | 0 | 木/水共用 1 张；土系借用金系 | **缺失独立木系藤蔓、水系冰涟、土系岩盾/震地、受击/死亡 VFX** | 五行特效仅 4 选 1 平面贴图淡出，层次薄弱 |
| **Niagara 粒子系统** | 0 自建（引用引擎 2 个模板） | 2 (`DirectionalBurstLightweight`, `NS_Fire`) | 0 | 0 | 2（UE 引擎内置默认模板） | 缺少五行差异化 Niagara 粒子发射器 | 仅通用点状爆发与火盆火焰 |
| **UI 框体/按钮/横幅** | 24 纹理 | 24 (`14 Banner + 5 Btn + 5 Frame`) | 0 | 24（Python Pillow 绘制国风漆金纹框） | 0 | 字体 `FF_RiftChinese`（FontFace）被 `F_RiftChinese` 间接引用 | 部分 Banner 与敌方血条在 1280×720 下存在布局重叠 |
| **音频：BGM** | 1 | 1 (`BGM_LanruoTemple`) | 0 | 1（`game_sfx_synth.py` 物理建模古琴/洞箫合成 WAV） | 全状态复用 1 首 | **缺失主菜单/探索/精英/Boss/胜利/失败音乐与淡入淡出状态机** | 1 首循环到底，Boss 战与失败无氛围转换 |
| **音频：SFX** | 9 | 9 (`CardHover/Play`, `Fire/Electro/Frost`, `ShieldClang`, `ComboCrit`, `AnvilForge`, `EnemyHit`) | 0 | 9（Python 波形合成 WAV） | 木系复用 `CardPlay`，土系复用 `AnvilForge` | 缺少受击破盾、敌人死亡、升级、海克斯、按钮点击、Boss 吼叫等独立音效 | 合成音色偏单薄，缺乏层次与随机音高/音色变体 |
| **3D 道具与模型 (`RiftTable/Meshes`)** | 39 | 约 10 个在用（桌框/灯笼/铜炉/铁砧/铜铃/牌堆/底座/水晶/长剑/冲击环） | 0 | 39（`rift_table_builder.py` GeometryScript 几何体拼接） | 0 | **28+ 个旧西式原型死网格**（`SM_EnemyHound`, `SM_EnemyCultist`, `SM_GuardAxe`, `SM_BossHammer`, `SM_HeroHelm` 等） | 大量早期西式地牢原型残留于 `Content/RiftTable/Meshes/` |
| **KayKit 外部道具** | 22（7 套网格+材质+贴图） | 4 套网格在用 (`candle_triple`, `chest_gold`, `pillar_decorated`, `wall_arched`) | 0 | 0 | 22（KayKit 开源低多边形素材） | `banner_patternA_red`, `barrel_large`, `torch_mounted` 3 套未在兰若寺地图使用 | **`pillar_decorated`（西式盾牌石柱）与 `chest_gold` 明显破坏国风聊斋美学** |
| **骨骼角色与动画 (`Characters/Mannequins`)** | 119 | **0（实际运行时全部空跑！）** | 0 | 0 | 119（UE 默认 Manny/Quinn 模板） | **全部 119 个资产在当前 HD-2.5D 玩法中无法触发** | `HERO_PAWN`/`ENEMY_SLOT_*` 是 `Plane` 无骨骼组件，`_play_char_anim` 静默跳过 |
| **旧铜炉线遗留 (`Content/AegisForge/`)** | 38 | 0（新游戏线不加载） | 0 | 38（1 地图 + 18 材质 + 19 网格） | 0 | 保留仅供历史测试 `test_week4_playable_console_and_voice.py` 回归 | 不可擅删（受旧测试保护），但属于历史遗产 |

---

## 二、重复度与内容密度关键审计结论

1. **真实独立原创 AIGC 资产总数 = `12` 个**（6 张角色/妖魔立绘 + 4 张 VFX 叠加图 + 1 张兰若寺背景 + 1 张八卦桌垫），**不是 77 张**（其余 65 张纹理为 Pillow 程序化卡牌/UI 框、PBR 纹理与占位卡图）。
2. **卡牌（24 张）存在显著功能重叠**：例如 6 张卡同时提供“单体/群体伤害 + 护盾”，缺少清晰策略分工，且卡图烘焙旧文案 `×2` 必须解耦为“纯插画卡面 + 运行时动态渲染数值与文字”。
3. **敌人（10 个）存在 50% 视觉复用 + 90% 行为同质**：需在 Phase 4C 先从机制上区分（蓄力/护盾姿态/召唤/诅咒/反击/Boss 阶段），再在 Phase 4D 补齐对应独立立绘与音效。
4. **场景与音频状态单一**：当前只有 1 套视觉主题与 1 首 BGM，是造成“流程单一”的第二大根因。
