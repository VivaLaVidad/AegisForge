# Phase 4D 《聊斋志异·五行铸剑》玩法与视觉品质升级报告 (`PHASE4D_GAMEPLAY_VISUAL_REPORT.md`)

## 1. 实际落地的玩法与视觉升级（`rift_table_game.py` + UE 5.9 资产）
1. **章节场景与氛围切换（原创 AIGC 黑山幽冥殿）**：
   - 新增原创 Nano Banana 16:9 暗黑水墨场景背景 `T_BG_BlackMountainShrine.png`（2048×1024 POT，QA 通过）并经 `UnrealEditor-Cmd.exe` 真实导入 UE 5.9 为 `/Game/RiftTable/Textures/T_BG_BlackMountainShrine.uasset` 与 `/Game/RiftTable/Materials/MI_BG_BlackMountainShrine.uasset`。
   - 第 1–3 波保持兰若古刹暖烛氛围；第 4–5 波自动切换至**黑山幽冥殿**背景材质并将桌面烛火光源染为幽冥猩红，打破单一场景重复感。
2. **Boss 二阶段战场规则变化（血月献祭机制）**：
   - `黑山老妖 [BOSS]` 跌破 50% 血量后除 +30 盾与招魂复生/召唤外，正式激活 **`boss_blood_moon_active`（血月领域）**：战场覆上动态猩红血月氛围光晕，且场上存活的召唤鬼卒每回合行动时会为 Boss 献祭回复 **+8 生命**，迫使玩家在「先斩鬼卒断奶」与「强杀 Boss」间做出真实战术抉择。
3. **HD-2.5D 防御/镜反视觉辨识度与 UI 降噪**：
   - 玩家持有护盾时，主角周围常驻缓慢旋转的八卦玉金光盾光环；镜妖开启 `MIRROR_WARD` 时，其立绘外圈显示脉冲银青镜反护环。
   - 打开行囊/地图/熔炼确认弹窗时自动隐藏悬停卡牌详情框，消除界面叠字遮挡。

## 2. 诚实边界与未完成项
- 角色表现当前为 HD-2.5D 工笔立绘 + 程序化冲刺/后坐力/光环/冲击波粒子，**尚未制作逐帧骨骼/Flipbook 动画**（未声称具备骨骼动画）。
- 真人手动试玩（`HUMAN_PLAYTESTED`）仍为 `NOT_VERIFIED`。
