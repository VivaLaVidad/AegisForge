# AegisForge Phase 4 — 游戏重构、AIGC 管线与 AI-Native 研发平台设计冻结方案 (`PHASE4_GAME_REDESIGN_AND_ARCHITECTURE.md`)

> **文档性质**：Phase 4A 完整设计冻结草案。覆盖游戏核心体验重构、渐进式新手教程、初始卡组与数值模型、多策略仿真设计、差异化敌人与 Boss 机制、LevelSpec v2 扩展、视听 AIGC 资产规范、可复用 Agent Core + Game Adapter 架构、真实 LLM→UE5 端到端闭环、Phase 4B–4F 文件级实施计划与验收标准。**等待项目所有者确认第 10 节关键决策后再进入 Phase 4B 编码。**

---

## 一、重新定义游戏核心体验

### 1.1 游戏定位与核心循环
- **类型**：中式志怪战术构筑卡牌 Roguelike（《聊斋志异·五行铸剑》）
- **玩家角色**：夜宿兰若古刹的游方铸剑道人，以五行灵气与随身法剑应对志怪妖魔。
- **核心策略命题（为什么好玩？）**：
  - **每回合最重要的 2 个决策**：
    1. **攻防能量分配**：每回合 `3` 点能量，敌人意图明确可见（直攻 / 蓄力重击 / 护体 / 诅咒 / 召唤），**攻击牌几乎不给护盾、护盾牌几乎不给高伤**——玩家必须真实权衡“挡住下回合重击”还是“抢杀残血妖魔”。
    2. **五行印记编排（进阶核心）**：单张牌本身数值克制（1 费 ≈ `6 伤` 或 `6 盾`），但先挂印记再用相生属性引爆可获得 **`×1.65` 爆发 + 专属元素效果**（木生火挂灼烧、火生土得护盾、土生金破盾、金生水减攻寒渊、水生木回血抽牌），让“打牌顺序”产生 1.6× 的策略回报差距！
- **失败后愿意重开的原因**：单局 10~15 分钟，战败时给出基于 `combat_events` 的明确死因诊断（“第 4 回合未格挡黑山重击 -22 血”），让玩家意识到“只要留 1 张盾/提前破防就能过”，驱动下一局优化构筑与路线。

### 1.2 系统“做减法”决策清单（消除认知过载）

| 现有系统 | 当前问题 | Phase 4 处置方案 | 理由与影响 | 回滚方案 |
|---|---|---|---|---|
| **开局即弹 3 流派 + 6 劫难** | 新玩家尚未玩懂 1 局就被迫在 18 个选项里盲选 | **首次游玩直接进入标准道人新手教程局**；完成教程或点“跳过教程”后解锁 3 流派与劫难 | 将前 30 秒决策点从 18 个降至 1 个；老玩家 1 键跳过 | 保留 `CLASS_SELECT` 与 3 流派全部数据，仅受 `tutorial_completed` 标志控制 |
| **开局即显示连击倍率 (`combo_mult`)** | 与五行相生倍率叠加导致伤害爆炸且新玩家不理解 | **从首局基础战斗移除/延后**：前 2 场战斗禁用连击倍率（锁定 `1.0x`），改为仅由特定进阶遗物/流派激活 | 消除无脑叠乘膨胀，突出“五行相生”作为唯一核心放大器 | 配置项 `enable_turn_combo_mult` 可切回 |
| **首波即开八卦换牌 `[V]`、五行转象 `[X]`、神兵打铁 `[U]`、海克斯、画皮夺舍 `[Q]`** | 6 套外挂按钮首战挤满屏幕且破坏数值平衡 | **按进度分阶段解锁**：教程战全隐藏 → 第 2 层解锁卡组构筑与路线 → 第 3 层解锁五行转象 `[X]` 与灵泉/黑市 → 精英战后解锁神兵锻造 `[U]` 与海克斯（**削弱过强棱彩词条数值**）→ Boss 战开放完整机制 | 每 1 个新机制在玩家掌握前 1 个后再出现 | 保留 `F9` 开发者全解锁开关（收进 `F12` 调试菜单） |
| **开发调试 UI (`Release:...`, `[G]`, `[F9]`) 常驻主屏** | 破坏国风沉浸感，增加视觉噪音 | 默认收起至 **`F12` 研发调试浮层**（仅保留极简右下角小版本号角标，按 `F12` 展开 M1/M2 Release Hash 与 Agent 管线遥测） | 玩家界面纯净度提升，演示时按 `F12` 秒切工程视角 | 环境变量 `AEGISFORGE_SHOW_DEV_HUD=1` 可在自动录屏时常显 |

---

## 二、渐进式新手教程设计（Tutorial 0 – Tutorial 5）

由独立模块 `tutorial_controller.py` 状态机驱动（支持跳过、重玩、进度落盘 `tutorial_progress.json`、每个节点绑定可测验收条件）：

| 阶段 | 场景与敌人配置 | 屏幕仅可见 UI | 玩家动手完成的教学动作（零长篇弹窗） | 通过条件 & 验收断言 |
|---|---|---|---|---|
| **T0：认识战场（前 20 秒）** | 单名基础妖魔 `孤魂纸人 (18 HP, 意图: 攻击 6)`；手牌仅 `3` 张（2 张 `剑斩 1费6伤` + 1 张 `护身符 1费6盾`） | 生命、能量 `3/3`、3 张手牌、敌人血条与意图、结束回合 | 顶部单行聚焦提示：“你每回合有 3 点能量，点击【剑斩】攻击纸人”；非目标区域轻度压暗 | 玩家首次选中并观察伤害预览 |
| **T1：第一次攻击** | 同上 | 同上 | 打出 2 张 `剑斩`（消耗 `2/3` 能量，敌人 `18 → 6 HP`），实时看到剑光 VFX、飘字 `-6` 与能量剩 `1/3` | `CARD_IMPACT_RESOLVED` 触发且敌人 `hp == 6` |
| **T2：看懂意图与第一次防御** | 敌人仍存活 (`6 HP`) 且头顶红字闪烁 **`意图：攻击 6`**，手牌剩 `护身符 (1费6盾)` | 高亮敌方意图图标 + `护身符` + 结束回合铜铃 | 提示：“纸人下回合将攻击 6 点！打出【护身符】格挡，再按【空格】结束回合”；敌方攻击被护盾 `6 → 0` 完美挡下（飘字 `完全格挡!`），下回合玩家补刀击杀 | 实测 `ENEMY_ACTION_RESOLVED` (`shield_absorbed == 6, hp_loss == 0`) 且战斗胜利 |
| **T3：理解五行相生（第 2 战）** | 单名木灵妖魔 `藤影画皮 (32 HP, 无初始印记, 意图: 攻击 8)`；手牌含 `青木符 (1费4伤挂木印)`、`离火斩 (1费7伤)`、`厚土盾 (1费7盾)` | 首次亮起敌人印记槽与牌面五行角标 | 玩家若先用 `青木符` 挂 `[木印]` 再打 `离火斩`，屏幕触发 **`木生火 ×1.65！`**（`7 → 12 伤 + 4 灼烧`）；若顺序相反则仅造成 `7` 伤并在回合末局部提示“下次先挂木印再用火牌可触发相生暴击” | 玩家实际触发 1 次 `SHENG` 反应并击败敌人 |
| **T4：第一次卡组成长** | 第 2 战胜利后 | 弹出 3 选 1 奖励卡 + 铜钱 `+30` + 牌库计数 (`8 → 9`) | 玩家选择 1 张新牌（或跳过拿铜钱），随后打开简化的 3 层分支路线图（左：战斗 / 右：灵泉回血） | `master_deck` 增长 +1 且进入 `ACT_MAP` |
| **T5：解锁高级机制** | 正式局第 2 幕起逐步解锁 | 依次开启黑市删牌/精炼、五行转象 `[X]`、神兵锻造 `[U]`、聊斋奇遇事件、精英战海克斯、终局 Boss | 每次新系统首次开放时仅展示 1 句操作高亮引导 | 全部 5 步教程可随时按 `ESC/跳过教程` 直通完整流派模式 |

---

## 三、初始卡组与核心数值重构方案

### 3.1 严格数值基线（消除 2.5×–4× 膨胀）
- **能量与抽牌**：每回合 `3` 能量，抽 `5` 张牌；玩家基础生命 `70`（剑修 `70` / 符师 `80` / 鬼道 `68`）。
- **单卡 1 费标准模型（攻防严格分离！）**：
  - **纯基础攻击（1 费）**：`6~7` 伤（挂印记时 `5~6` 伤，不带护盾）。
  - **纯基础防御（1 费）**：`6~7` 盾（不带伤害，或附带 `1` 抽牌时降至 `5` 盾）。
  - **攻防兼备牌（仅限稀有/2 费）**：如 `厚土金钟罩` 重构为 **1 费纯防 `8 盾 + 挂土印`（`0` 伤）** 或 **2 费 `7 伤 + 11 盾`**，彻底恢复攻防博弈！
  - **0 费牌**：`3~4` 伤或仅功能性换色/抽牌（绝不同时给高伤+免费抽牌+叠连击）。
  - **相生反应奖励**：保留共享内核 `×1.65`（不改受保护 `resolver.py`！），通过降低单卡基础伤害（`14 → 7`），使 `离火焚天斩` 单打 `7 伤`、触发 `木生火` 为 `12 伤 + 5 灼烧`——既爽快有策略回报，又绝不会 1 张卡秒杀第 1 波满血敌人！

### 3.2 重构后的 8 张新手初始卡组（认知极简、攻防清晰）
- `3× 凡铁剑斩`（1 费，金，`6` 伤）— 纯基础攻
- `3× 护心符盾`（1 费，土，`6` 盾）— 纯基础防
- `1× 青木生息`（1 费，木，`5` 伤 + 挂 `[木印]` + 抽 1）— 挂印启动器
- `1× 离火焚天斩`（1 费，火，`7` 伤 + 挂 `[火印]`，对 `[木印]` 触发 `×1.65` + 灼烧）— 核心联动终结技
- **策略验证**：第 1 回合 `3` 费最多打出 `18~20` 伤（若全攻则 `0` 盾吃满敌方反击），无法 1 回合清场 `46~54 HP` 的首战双怪，玩家**必须看敌人意图决定“2 攻 1 防”还是“1 攻 2 防”**！

### 3.3 六策略自动化数值评估体系（取代单一贪心模拟器）
在 `apps/forge_backend/game_data/balance/multi_policy_eval.py` 实现 **6 种策略 Bot**（每种策略在固定种子配对 CRN 下跑 `N = 200` 局，输出胜率、95% Wilson CI、平均回合数、平均每回合伤/盾、单战掉血、卡牌使用率与死亡波次分布）：
1. **`random_clicker`（随机瞎点 Bot）**：合法手牌随机乱点 —— **目标胜率 `< 15%`**（直接杜绝“随便点也能赢”！）。
2. **`aggro_only`（纯莽夫进攻 Bot）**：优先打高伤牌不打盾 —— **目标胜率 `20% ~ 35%`**（证明无视敌方意图必遭惩罚）。
3. **`turtle_defense`（纯龟缩防御 Bot）**：优先叠满护盾 —— **目标胜率 `20% ~ 35%`**（证明纯拖回合会被敌方成长/蓄力耗死）。
4. **`energy_saver`（低费节奏 Bot）**：按费用低到高打满能量 —— **目标胜率 `35% ~ 45%`**。
5. **`element_synergy`（五行联动优先 Bot）**：主动先挂印记再打相生/相克 —— **目标胜率 `50% ~ 62%`**。
6. **`rule_aware_tactical`（意图感知+破防策略 Bot）**：根据敌人下回合攻击/蓄力动态分配护盾并打五行破防 —— **目标胜率 `60% ~ 72%`**。
- **诚实免责声明**：明确标注所有 Bot 数据仅代表“策略区分度与数值梯度工程验证”，不等同于真人玩家主观乐趣与留存。

---

## 四、敌人机制、Boss 战与关卡流程差异化重构

### 4.1 告别 `(turn + slot) % 3`：数据驱动敌人行为模式表 (`enemy_ai_patterns.py`)
每个敌人实体新增结构化 `behavior_profile`（向后兼容旧 Release，缺省时回退原规则）：

| 敌人（聊斋原著） | 战斗身份 | 独特循环机制与玩家反制方法 |
|---|---|---|
| **画皮恶鬼**（普通） | 伪装破盾型 | Turn 1 施放 `画皮伪装 (+10 盾 + 挂木印)`；若玩家用 `火/金` 击碎伪装盾触发 **破皮虚弱（受额外 10 真伤并眩晕）**，否则下回合重击 `13` |
| **阴司纸人童**（普通） | 冥纸干扰型 | 每 2 回合向玩家弃牌堆塞入 1 张 `冥纸咒符`（占手牌、1 费消耗销毁，留在手中回合末扣 `3` 血），迫使玩家优先击杀或抉择烧费 |
| **黄符尸变僵尸**（普通） | 蓄力重锤型 | 奇数回合 `蓄力聚煞`（头顶明确预警 `下回合重击 18！`，期间脆弱），偶数回合释放 `18` 伤重击；迫使玩家留足护盾或破防打断 |
| **青面陆判官**（精英） | 生死簿机制型 | 开战挂 `生死簿倒计时(3回合)` 并召唤 `判官笔影`；玩家需在 3 回合内击破其韧性条撕毁生死簿，否则触发 `20` 点勾魂重创 |
| **画壁镜魔**（Phase 4E LLM 生成示范精英） | 镜像反击型 | 进入 `镜面姿态` 时反射玩家打出的第一张高伤单体攻击（需先用低伤/护盾/群体牌破镜，或用五行相克碎盾解除） |
| **千年树妖姥姥**（精英） | 召唤协同型 | 每 2 回合召唤 1 只 `槐根小妖`（存活时为姥姥每回合回 `+6` 血与 `+4` 攻），迫使玩家在群体清小怪与集火本体间抉择 |
| **黑山老妖**（终局 2 阶段 Boss） | 阶段转换 + 五行护法 | **Phase 1（100%→50% HP）**：交替“百鬼夜行（全体攻击+塞冥纸）”与“幽冥聚盾（需五行相克破盾）”；**Phase 2（≤50% HP 触发专属 Boss 登场/转场演出）**：切换幽冥血月光照与 Boss 激昂 BGM，每 2 回合根据玩家上回合最高频属性切换自身五行免疫盾并预警 `天劫灭世 (26 伤)`，必须破防打断！ |

### 4.2 关卡主题差异与 `LevelSpec v2` 扩展
将 10 层路线划分为 **3 大差异化主题幕（Act）**，每幕拥有独立背景画、灯光色温、BGM 状态与专属敌人/事件池：
- **第 1 幕（层 1–3）：兰若寺荒庭** — 冷月青雾、画皮/纸人/僵尸基础战 + 灵泉/初遇聂小倩事件。
- **第 2 幕（层 4–7）：古槐鬼市** — 幽绿鬼火与红灯笼暖冷对冲、树妖/陆判/画壁镜魔精英战 + 黑市删牌/精炼/婴宁事件。
- **第 3 幕（层 8–10）：幽冥黑山殿** — 暗红业火血月、终局 Boss 黑山老妖二阶段决战。

**`LevelSpec v2` 结构化扩展**（新增可选字段，完全向后兼容 Phase 3 `LevelSpec v1`）：
- `theme_id`（`lanruo_courtyard` / `ghost_market` / `black_mountain_hall`）
- `lighting_profile`（主光色温、雾效密度与颜色、点光源组）
- `audio_profile`（`explore_bgm`, `combat_bgm`, `elite_bgm`, `boss_bgm`, `victory_stinger`, `defeat_stinger`）
- `enemy_profiles`（引用 `behavior_profile_id`、阶段阈值、召唤表）
- `tutorial_hooks`（可选教学步骤配置，普通关卡为 `null`）
- `combat_rule_overrides`（如教学局 `enable_turn_combo_mult: false`, `enable_hex_drop: false`）

---

## 五、视觉与音频 AIGC 规范与资产溯源流水线

### 5.1 视觉规范（拒绝“仅换色”）
- **卡牌视觉重构**：插画与文字彻底解耦——底图采用纯国风工笔水墨插画（无烘焙文字）+ 5 行专属纹章框，所有名称/费用/攻防数值/描述由 UE5 HUD 从活跃 Release JSON 实时绘制（彻底消灭 `×2` 过期贴图问题）。
- **五行差异化视觉语汇（形状 + 动态 + 材质，不止换色）**：
  - **金**：锐利银金斜斩弧光 + 火星溅射；
  - **木**：翠绿荆棘藤蔓自地表缠绕升起 + 落叶粒子；
  - **水**：青蓝墨浪环形涟漪 + 霜晶凝结；
  - **火**：赤金爆裂火轮 + 升腾余烬；
  - **土**：厚重玄石八卦阵印压落 + 碎石震屏。
- **受击 / 防御 / 死亡与 Boss 演出**：为 HD-2.5D 立绘材质 `M_LiaozhaiSprite25D` 增加受击闪白参数、死亡水墨消散（Opacity/Dissolve）参数、防御八卦光盾脉冲、Boss 二阶段镜头拉近 + 灯光切换为血红。
- **清理违和道具**：替换兰若寺地图中的西式 `KayKit/pillar_decorated` 与 `chest_gold` 为中式古刹木柱、香炉与漆金宝箱/法坛。

### 5.2 状态驱动音频规范 (`audio_director.py`)
- 建立 6 态音频状态机（支持 `0.8s` 音量平滑交叉淡入淡出）：`MENU_EXPLORE` → `COMBAT_NORMAL` → `COMBAT_ELITE` → `COMBAT_BOSS` → `VICTORY_STINGER` / `DEFEAT_STINGER`。
- 补齐 5 行独立打击音效、护盾格挡/破盾音效、敌人蓄力预警音、抽牌/出牌/按钮反馈音。

### 5.3 资产溯源清单元数据 (`data/aigc_assets/asset_manifest.json`)
每件 AIGC 资产强制经 **需求 → Prompt → 生成 → 尺寸/Alpha/静音/响度自动 QA → 人工审批 → UE5 导入 → 实体绑定 → Release**，每条记录必含：
`asset_id`, `asset_type`, `source` (`aigc_generated` / `procedural` / `licensed_cc0` / `ue_builtin`), `provider`, `model`, `prompt`, `generation_parameters`, `license`, `file_hash`, `dimensions_or_duration`, `qa_passed`, `review_status`, `target_game`, `target_entity`, `release_id`。生成草稿写入 `data/aigc_staging/`，未审批绝不污染正式 `ue5_rift_echoes/Content/`。

---

## 六、可复用 AI Agent 生产架构（通用 Core + Game Adapter + Engine Adapter）

### 6.1 架构原则：拒绝盲目 Multi-Agent，复用 Phase 1.5 生产底座
直接复用已通过 Phase 1.5 独立安全/可靠性验收的 `CopilotOrchestrator`（SQL CAS 状态机 + L0–L4 Policy + Approval + Idempotency + Trace），不另起炉灶，仅在其之上构建 **4 层清晰解耦架构**：

```mermaid
flowchart LR
    subgraph Core["1. 通用 Agent Core (零游戏硬编码)"]
        P["StructuredLLMProvider<br/>(真实LLM+JSON Schema+重试降级+Token/延迟统计)"]
        O["CopilotOrchestrator (Phase 1.5)<br/>(状态机/审批/幂等/Trace/Cost Ledger)"]
        A["AIGC Asset Pipeline<br/>(图像/音频生成+QA+Manifest)"]
    end
    subgraph Roles["2. 专业生产任务能力 (单编排图 + 专用工具集)"]
        R1["Tutorial Design Toolset"]
        R2["Combat & Balance Toolset"]
        R3["Level & Encounter Design Toolset"]
        R4["Art / Audio Direction Toolset"]
        R5["Game QA / Eval Toolset"]
    end
    subgraph Adapter["3. Game Adapter (可插拔游戏适配层)"]
        G1["LiaozhaiRoguelikeAdapter<br/>(《五行铸剑》实体/规则/6策略仿真)"]
        G2["SecondGenreAdapter (Phase 4F)<br/>(轻度RPG遭遇/经营配置最小验证)"]
    end
    subgraph Engine["4. Engine Adapter (可插拔引擎层)"]
        E1["UE59ReleaseAdapter<br/>(不可变Release + SHA-256 + Builder + PIE事件回传)"]
    end
    Core --> Roles --> Adapter --> Engine
```

### 6.2 首批优先落地的 4 个高价值 Agent 能力（及其严格 I/O 契约）

| Agent 能力（工具集） | 输入 (Input Schema) | 结构化输出 (Output Schema) | 调用的确定性工具 | 门禁与回滚 |
|---|---|---|---|---|
| **1. Level & Encounter Design Agent**（P0 端到端闭环主角） | `design_prompt: str`, `act_theme: str`, `target_difficulty: str`, `existing_release_id: str` | `EncounterPackageProposal`（新敌人列表含 `behavior_profile` + 新/调卡牌 + `LevelSpec v2` + `audio/theme` 绑定 + 叙事台词） | `get_active_release`, `validate_level_spec`, `validate_entity_schema`, `run_multi_policy_sim`, `repair_proposal_bounded(<=3)` | Schema + 10 项空间/规则校验 + 6 策略仿真胜率门禁 + **L4 人工审批** → 发布新 Release |
| **2. Combat & Balance Agent** | `release_id: str`, `target_policy_bands: dict` | `BalanceAuditAndPatchProposal`（6 策略 CRN 指标、异常卡牌/敌人定位、最小数值补丁） | `run_multi_policy_sim(N=200, paired_crn=True)`, `compute_ci95`, `diff_release` | LLM 不得口头断言“平衡”，必须引用配对 CRN 95% CI 结果 |
| **3. Tutorial Design Agent** | `game_mechanics_graph`, `max_concepts_per_step: int = 2` | `TutorialSequenceSpec`（T0–T5 教学配置、解锁门控、操作提示与自动化验收用例） | `check_cognitive_load_budget`, `run_tutorial_eval_harness` | 每步新概念数 `<= 2`，教程通关率 100% 确定性通过 |
| **4. Art & Audio Direction Agent** | `entity_specs`, `style_bible_id` | `AssetGenerationRequestBatch` → 真实调用图像/音频生成 → `AssetManifestEntry[]` | `generate_image_asset`, `generate_audio_asset`, `run_asset_qa`, `import_to_ue5_staging` | 尺寸/透明通道/响度 QA + 人工审批后方可入正式目录 |

### 6.3 端到端真实闭环示范用例（Phase 4E 必过场景）
> **用例**：“生成一场以《画壁》为主题、带镜像反击与护盾反制机制的兰若寺精英遭遇战”
1. 用户提交自然语言需求 → `CopilotOrchestrator` 创建任务（记录 `execution_mode="live_llm"` 及真实 `model`/`prompt_tokens`/`completion_tokens`/`latency_ms`/`cost_usd`）。
2. **真实 LLM** 输出 `EncounterPackageProposal`（含新精英 `画壁镜魔` + `behavior_profile="MIRROR_COUNTER"` + 1 张配套反制牌 + `LevelSpec v2`）。
3. 确定性 Schema 校验 + 规则校验 + **6 策略 CRN 仿真**验证难度合理（如失败触发 `<= 3` 次有界自动修复，记录完整 Repair Trace）。
4. 触发 Phase 1.5 **L4 人工审批**（`WAITING_APPROVAL`）→ 审批通过后 `ReleaseManager` 创建新不可变 Release（如 `rel_p4_painted_wall_elite_v1`）并原子切换 `active_release.json`（保留旧 Release 一键回滚）。
5. **UE 5.9 实机 PIE 加载新 Release**：无需改代码，在兰若寺精英节点中**真实遭遇 `画壁镜魔` 并体验镜像反击机制**，PIE 回传结构化战斗事件，最后演示一键回滚至上一 Release 恢复原状！

---

## 七、分阶段文件级实施计划、风险、测试与工作量预估

| 阶段 | 核心交付目标 | 计划新增 / 修改的主要文件（严格避开 6 条受保护路径） | 阶段验收标准 | 预估工作量 |
|---|---|---|---|---|
| **Phase 4B：游戏核心体验与数值重构**（最高优先） | 新手教程 T0–T5、极简首屏、初始卡组与数值降膨胀、6 策略平衡仿真、卡牌动态文本渲染、战败复盘提示、开发者 HUD 收起至 `F12` | 新增：`aegis_tools/tutorial_controller.py`、`apps/forge_backend/game_data/balance/multi_policy_eval.py`；修改：`rift_table_game.py`（渐进委派）、`liaozhai_systems.py`；通过 `ReleaseManager` 发布新 Release `rel_p4_core_rebalance_v1`（不覆写 M1 历史快照） | 1) 随机瞎点 Bot 通关率 `<15%`，元素策略 Bot `50%~62%`；2) T0–T5 教程在 UE 5.9 PIE 实机跑通且可跳过；3) 首战不再 1 回合秒杀；4) 真人按新版试玩确认可上手 | **3–4 天** |
| **Phase 4C：敌人差异化、Boss 阶段与流程扩展** | 6 类差异化敌人行为模式、黑山老妖 2 阶段机制、3 幕路线主题差异、`LevelSpec v2` 扩展 | 新增：`aegis_tools/enemy_ai_patterns.py`；修改：`level_authoring.py`（向后兼容 v2 字段）、`lanruo_level_builder.py`、`rift_table_game.py`；发布新 Release `rel_p4_encounters_v1` | 1) 至少交付 2 场机制截然不同的可玩新遭遇（蓄力/冥纸/召唤/判官/镜像）；2) 黑山老妖二阶段实机触发；3) 全量 pytest + UE 5.9 PIE 实机截图证据 | **3–4 天** |
| **Phase 4D：视听 AIGC 真实资产管线** | 资产 Manifest 与自动 QA 门禁、新主题背景（鬼市/黑山殿）、新敌人独立立绘、纯插画无字卡面、五行独立 VFX、多状态音频机（探索/普通/精英/Boss/胜/负） | 新增：`apps/forge_backend/services/aigc_asset_pipeline.py`、`aegis_tools/audio_director.py`、`data/aigc_assets/asset_manifest.json`；替换违和 KayKit 西式道具；通过 UE5 Python 批量导入资产并实机验证 | 1) 新背景/立绘/VFX/多状态音频全部真实导入 UE 5.9 并在 PIE 中可触发；2) 100% 资产带可溯源 Manifest（来源/Prompt/Hash/QA/授权）；3) 0 过期 `×2` 卡面残留 | **3–4 天** |
| **Phase 4E：真实 LLM Agent 内容生产闭环** | `StructuredLLMProvider` 接入真实模型、4 个生产工具集接入 `CopilotOrchestrator`、端到端“自然语言 → LLM → 校验/修复 → 6策略仿真 → L4审批 → Release → UE5 PIE 实机运行与回滚” | 新增：`apps/forge_backend/copilot/llm_provider.py`、`apps/forge_backend/copilot/game_production_tools.py`、`apps/forge_backend/copilot/production_workflows.py`；修改：`copilot_routes.py`、`orchestrator.py` | 1) 至少 1 个完整真实 LLM（非 Mock）生成的精英遭遇战在 UE 5.9 PIE 实机游玩通过；2) 落盘真实 `model`/`tokens`/`latency_ms`/`cost`；3) 一键回滚旧 Release 验证通过 | **3–4 天** |
| **Phase 4F：Game Eval Harness 与跨游戏 Adapter** | 统一 `GameAdapter` / `EngineAdapter` 抽象、自动化评测报表（游戏体验/数值/AIGC/Agent/UE5 五维指标）、第二种游戏类型（轻度 RPG 遭遇配置）最小迁移验证 | 新增：`apps/forge_backend/adapters/base.py`、`liaozhai_adapter.py`、`rpg_encounter_adapter.py`、`tests/test_phase4_eval_and_cross_game.py` | 1) `CopilotOrchestrator` 零《五行铸剑》硬编码；2) 第二个游戏类型通过同一编排/校验/审批/发布链路验证；3) 全量回归 100% PASS | **2–3 天** |

---

## 八、主要风险与缓解预案

| 风险 | 概率 | 影响 | 缓解措施 |
|---|---|---|---|
| **重构 `rift_table_game.py` 破坏已有 265 项回归或 PIE 启动** | 中 | 高 | 严禁大重写；每次只抽出 1 个独立协作者类，保留旧方法签名与完整 Phase 3.1 业务测试门禁 |
| **数值重构后影响 M1 历史单测（如断言 `CARD_EmberSlash` `14` 伤）** | 高 | 中 | **历史 `data/canonical/` 与 `rel_m1_copy_aligned_v1` 保持只读不动**；Phase 4 新数值发布为新不可变 Release（`rel_p4_*`），旧测试继续锁死 M1 快照，新测试验证 Phase 4 Release |
| **真实 LLM JSON 输出不稳定 / 费用超预算** | 中 | 中 | 强制 Structured Output + Pydantic Strict 校验 + 有界 `<= 3` 次修复 + 单任务 Token/耗时上限 + 离线测试时显式标记 `execution_mode=mock` |
| **AIGC 图像/音频风格不统一或版权模糊** | 中 | 中 | 统一 `style_bible` Prompt 前缀 + 自动 Alpha/尺寸/响度 QA + `asset_manifest.json` 强制记录模型、参数与授权状态 |
| **UE 5.9 运行时再次自动修改 `DefaultEngine.ini`** | 高 | 低 | 每次提交前检查 `git diff -- ue5_rift_echoes/Config/DefaultEngine.ini`，绝不误提交临时 Token |

---

## 九、当前最值得优先实现 vs 不应现在开发

- **现在立即优先（Phase 4B → 4C）**：① T0–T5 渐进式新手教程与极简首屏；② 攻防分离的初始卡组与数值降膨胀 + 6 策略仿真校准；③ 牌面动态文字解耦；④ 差异化敌人 AI 行为与 2 阶段 Boss；⑤ 随后推进 Phase 4D 视听资产与 Phase 4E 真实 LLM→UE5 闭环。
- **明确不现在开发**：独立 Win64 `.exe` C++ 重写、3D 骨骼模型自动生成集群、多 Agent 复杂群聊框架、实时语音闲聊 NPC、空洞数据大屏。

---

## 十、需要项目所有者确认的 4 项关键决策（附专业默认建议）

请审阅以下 4 项直接影响游戏方向与后续投入的决策；**若您同意默认建议，直接回复“同意默认方案，启动 Phase 4B”即可立即进入 Phase 4B 实施**：

1. **【决策 1：首次进游戏流程】**
   - **默认建议（推荐）**：首次进入默认直达 **T0–T5 渐进式新手教程**（单道人标准牌组、隐藏复杂按钮、第 1 战先学攻防意图、第 2 战学五行相生），右上角提供随时可点的“跳过教程 → 完整模式（3 流派 + 劫难）”。
   - **备选**：保留开局三流派界面，仅把教程作为按钮入口（风险：新玩家前 30 秒仍然过载）。
2. **【决策 2：卡牌数值与 Release 演进方式】**
   - **默认建议（推荐）**：保持 M1 历史快照 `rel_m1_copy_aligned_v1` 与 `apps/liaozhai_combat_kernel/resolver.py` 100% 不可变，通过 `ReleaseManager` 发布全新 **`rel_p4_core_rebalance_v1`**（1 费攻防分离 `6~7` 伤 / `6~7` 盾、首战双怪不可 1 回合秒杀、6 策略 Bot 验证随机瞎点 `<15%`）。
   - **备选**：直接修改 `data/canonical/card_catalog.json`（风险：会触发历史 M1 回归断言变更，不推荐）。
3. **【决策 3：Phase 4D 视觉与音频 AIGC 资产落地方式】**
   - **默认建议（推荐）**：沿用并升级 **HD-2.5D 国风工笔水墨立绘 + 独立五行 VFX + 多主题背景（通过本环境 Nano Banana 图像生成能力产出并经自动 QA 导入 UE5）+ 多状态国风音频（探索/普通战/精英战/Boss战/胜/负，可由可溯源开源授权音频或升级版多音色物理合成+混音管线落地）**，彻底替换违和西式 KayKit 道具，并在 Manifest 中 100% 诚实标注资产来源。
   - **备选**：暂停等待本地部署 ComfyUI + AudioLDM2 大模型（风险：显存与环境配置耗时久，拖慢核心可玩性交付）。
4. **【决策 4：Phase 4E 真实 LLM 接入供应商】**
   - **默认建议（推荐）**：采用统一 OpenAI-Compatible / Gemini `StructuredLLMProvider` 抽象，优先支持 **DeepSeek / Qwen / Gemini API Key（通过本地 `.env` 注入，不入库）**，并在 Phase 4E 实测前向您确认您希望使用的具体模型与 Key（Phase 4B–4D 暂不需要 API Key）。
   - **备选**：仅使用本机 Ollama `qwen3:4b`（风险：4B 模型复杂 JSON Schema 首次通过率较低，但可作为本地零费用备选 Provider 同时兼容！）。
