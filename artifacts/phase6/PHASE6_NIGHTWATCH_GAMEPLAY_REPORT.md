# Phase 6 — 《夜巡司：百鬼档案》与《五行铸剑》双游戏玩法升级报告

## 1. UE 5.9 原生运行时与外部工具职责边界（诚实剖析）

| 层次 | 实际运行位置与实现 | 职责边界 |
|---|---|---|
| **UE 5.9 原生 PIE 运行时** | `NightWatchGameMode`、`NightWatchController`、`NightWatchHUD`（`@unreal.uclass()`，由 `init_unreal.py` 在打开 `L_NightWatch_Alley` 时自动绑定） | 采集真实键鼠输入（`WASD`/`左键`/`J`/`空格`/`E`/`F`/`1/2/3`/`R`）、执行帧循环 `receive_tick`、驱动 `NW_SealGate` 隐藏与 `NW_HeroLanternLight` 移动、通过 `GameplayStatics.play_sound_2d` 播放 8 种 WAV 音效、实时渲染多帧 Sprite Sheet 与青石板巷道 |
| **UE 5.9 关卡与资产** | `/Game/NightWatch/Maps/L_NightWatch_Alley`、`Textures/T_NW_*`、`Materials/MI_NW_AlleyGround`、`Audio/SFX_NW_*` | 3D 巷道地面、外墙、4 根石柱、东侧结界门、点光源与导入资产持久化存储 |
| **AegisForge 外部离线管线** | `apps/forge_backend/agents/phase6_monster_production_agent.py`、`services/aigc_sprite_pipeline.py`、`services/nightwatch_audio_pack.py` | 仅在构建/发布阶段执行需求设计、Schema 生成、规则校验、AIGC 抠图质检、WAV 合成与不可变 Release 封版，**游戏运行时零依赖 FastAPI 或外部 LLM** |

> 诚实说明：当前《夜巡司》核心碰撞与运动状态在 UE 5.9 嵌入式 Python `NightWatchRuntime` 内以 60Hz `receive_tick` 结算，并同步 3D 场景中的 `NW_SealGate` 与 `NW_HeroLanternLight`；画面主视图由 `NightWatchHUD` 实时绘制多帧 Sprite Sheet 与青石板平铺纹理，尚未迁移为 `CharacterMovementComponent` 3D 骨骼模型。

## 2. 《夜巡司：百鬼档案》Phase 6 核心升级内容

1. **显式角色动作状态机与三段连击**：
   - 状态：`IDLE | MOVE | ATTACK_1 | ATTACK_2 | ATTACK_3 | DODGE | SKILL | HIT_STUN | DEAD`（状态互斥，闪避与硬直期间禁止叠刀，三段斩递增伤害倍率 `1.0x / 1.15x / 1.45x` 且第 3 段斩弧扩大）。
   - 多帧动画驱动：主角按状态机实时切片播放 Nano Banana 4×2 动画帧表 `T_NW_HeroSheet`（待机/左右步/翻滚/挥刀/举灯/受击）。
2. **真实空间障碍、掩体与东侧结界门**：
   - 巷道配置 4 根实体石柱（`ALLEY_PILLARS`）执行圆-AABB 碰撞滑墙；远程鬼火弹幕撞柱即毁，可供玩家走位卡掩体。
   - 东侧祭坛结界门（`x = 240.0`）在集齐 3 处线索前物理阻挡进入；靠近 3 处线索（距离 ≤ 95）按 `F` 勘验推进递进案情，3/3 集齐后同步破除结界门并召唤区域 Boss。
3. **4 种差异化实时 AI 妖魔（含 Agent 端到端新产妖魔）**：
   - `怨灵游魂`（近战追击）、`纸灯鬼卒`（远程游走弹幕）、**`影刃夜叉`（`NW_ENM_ShadowYaksha`，Agent 新产突刺型刺客：红线蓄力突刺，撞击石柱触发 1.25 秒破防眩晕与 +25% 受击增伤！）**、`提灯魅影·夜巡首领`（二阶段真实伤害红圈幽冥灯爆 + 召唤怨灵护卫）。
4. **3 种真实生效法器 + 3 种成长强化 + 魂晶掉落**：
   - 法器（按 `1/2/3` 择取）：`镇魂铜铃`（闪避留 16 伤范围钟波）、`离火符囊`（第 3 段斩附加 3 秒灼烧）、`玄铁护心镜`（每 12 秒生成 1 层自动免伤盾）。
   - 成长强化：`淬刃`（+5 攻）、`固元`（+20 血上限/回 25 血）、`疾步`（+28 移速/-0.18s 闪避冷却）；按 `R` 重开完整复位。

## 3. 《聊斋志异·五行铸剑》Stage C 玩法深化

修改文件：`ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/rift_table_game.py`（`apps/liaozhai_combat_kernel/` 保持 `DIFF=0`）：
- **三大流派专属战术联动**：
  - 金系破甲反制：击碎敌方护盾触发`碎甲追击`（+8 穿甲金伤 + 4 护盾）；
  - 火系爆发灼烧：火牌命中灼烧目标触发`离火丹炉`（+1 能量返还，每回合 1 次）；
  - 木水持续调度：木/水牌联动木印或寒霜触发`青莲玉露`（+4 生命 + 抽 1 牌，每回合 1 次）。
- **黑山老妖二阶段血月反制**：水系牌命中二阶段黑山老妖（或挂寒霜）触发`寒水镇压血月`，直接阻断召唤物提供的 `+8 HP/回合` 血月回血，为玩家提供除集火清怪外的第二条战术解法。
- **十层地图节点真实后果**：实现 `resolve_map_route_node()`，覆盖 `ELITE`（+25 金币/+4 血上限）、`EVENT`（扣 6 血换 +18 金币与 +1 铸剑等级）、`SPRING`（回 22 血 + 1 颗回春丹）、`SHOP`（-15 金币换 +1 铸剑等级）。

## 4. 真人试玩指引与待验证项

- **打开方式**：UE 5.9 打开 `/Game/NightWatch/Maps/L_NightWatch_Alley`（自动绑定 `NightWatchGameMode`）点击 Play；或打开 `/Game/RiftTable/Maps/L_LanruoCourtyard_VS` 游玩《五行铸剑》。
- **待真人试玩验证**：`HUMAN_PLAYTESTED = NOT_VERIFIED`，待真人实操验证《夜巡司》三段斩手感、石柱引怪撞晕时机、8 种音效音量平衡以及《五行铸剑》三大流派与血月反制节奏。
