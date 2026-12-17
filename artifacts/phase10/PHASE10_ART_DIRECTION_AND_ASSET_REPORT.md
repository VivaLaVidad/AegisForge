# Phase 10 — 艺术指导、视觉规范与环境/敌人美术报告

## 1. Visual Art Bible（东方志怪暗黑幻想 × 宋代工笔水墨）

- **主视觉基调**：墨黑、黛青、旧宣纸暖白、氧化古铜与克制朱砂点缀，摒弃无意义荧光彩虹与低模西式卡通装饰。
- **五行专属色彩与形态规范**：
  - **金（METAL）**：冷金/月白高光，三道锐利斜向剑气与金属星屑；
  - **木（WOOD）**：墨绿/青翠，弯曲藤蔓灵根与散落墨叶；
  - **水（WATER）**：月白/深蓝，同心水墨波纹与寒霜冰晶；
  - **火（FIRE）**：朱砂红/熔金，扇形爆燃火羽与上升余烬；
  - **土（EARTH）**：赭石/玄黄，地面裂纹冲击波、碎岩与定向玄土荆棘反击。
- **渲染路径诚实说明**：《五行铸剑》运行在 UE 5.9 实机 PIE（`L_LanruoCourtyard_VS` 3D 舞台、3D 背景墙、3D HD-2.5D 角色立绘棋子、3D 点光源 + 60Hz `RiftTableHUD` 分层合成特效与 `GameplayStatics.play_sound2d` 音频）。本阶段所有 VFX 与氛围粒子均真实接入该实机渲染链，未伪造与玩法无关的独立 Niagara 演示。

## 2. 环境美术与敌人表现升级

- **三章节差异化氛围与动态环境粒子**：
  - 第 1–2 波（兰若古寺）：暖琥珀烛火微粒缓升；
  - 第 3 波（深山妖境，`MI_BG_DeepMountainMist`）：青墨山雾条带与飘落墨叶 + 精英战专属环境风声；
  - 第 4–5 波（黑山幽冥殿，`MI_BG_BlackMountainShrine`）：猩红血月余烬缓升 + 猩红暗角呼吸脉冲。
- **敌人危险预告升级**：当敌人意图为 `HEAVY` 或伤害 `>= 16`（如 `千年树妖姥姥[精英]` `意图: 重击 20`）时，在血条/意图铭牌外围渲染脉冲猩红蓄力预警光环，提升危险读秒辨识度。

## 3. 资产制作与接入清单

- 新增 6 项 44.1kHz PCM 东方志怪音频并导入 UE 5.9 `/Game/RiftTable/Audio/`（使游戏 #1 实机音频库扩至 **22 项 SoundWave**）：`AMB_DeepMountainWind`、`SFX_Elem_Metal`、`SFX_Elem_Wood`、`SFX_Elem_Water`、`SFX_Elem_Fire`、`SFX_Elem_Earth`。
- 复用并联动 Phase 9 已导入的 `MI_BG_DeepMountainMist`、`BGM_EliteCombat`、`BGM_BossPhase2`、`SFX_ShieldBreak`。
