# AegisForge Phase 4B.0 — 设计冻结规格书 (`PHASE4B_DESIGN_SPEC.md`)

- **阶段**：Phase 4B — Playable Core Rebuild（新手体验、核心战斗、数值系统、卡牌动态文本与 UE5.9 实机验证）
- **基线分支 / HEAD**：`feat/phase3-playable-vertical-slice @ 58b3cfb8adcc45d46d682413eca8e22d0f9e77d3`
- **基线实测**：`265` 项纯 Python 测试；活跃 M1 Release `rel_m1_copy_aligned_v1`；`UnrealEditor` (PID `24812`) 在线；`data/aegisforge_dev.db` 未变更（`2026/12/13 15:27:56`）。
- **受保护边界**：本阶段 **不修改** `apps/liaozhai_combat_kernel/resolver.py`、`apps/forge_backend/agents/config_gen_graph.py`、`data/releases/snapshots/rel_m1_*`、`data/releases/active_release.json`、`data/canonical/` 历史基线、`ue5_rift_echoes/RiftEchoes.uproject`、`L_RiftTable_Main.umap` 及历史测试断言。

---

## 一、源码实测：当前系统结构与 8 项核查结论

1. **首次启动状态**：`RiftTableRuntime.__init__`（`rift_table_game.py:678`）调用 `self.start_new_run(open_class_select=True)`，无条件进入 `CLASS_SELECT`（3 流派 × 6 劫难），未区分新老玩家。
2. **已有教程机制**：仅有极简整数字段 `self.tutorial_step`（0..3）与 `RiftTableHUD` L3905 的 3 行写死文本（其中第 1 行仍硬编码过期文案 `木生火 ×2.0`，且常被敌方血条遮挡），无独立状态机、无操作门禁、无持久化。
3. **教程完成状态保存方式**：新增轻量 JSON 状态文件 `ue5_rift_echoes/Saved/AegisForge/tutorial_progress.json`（与游戏存档及 Release 完全隔离，支持注入临时路径用于测试，文件损坏或异常退出时自动安全回退，绝不锁死正常游戏）。
4. **卡牌数据全链路**：
   `Release Snapshot (card_catalog.json)` → `RuntimeContentRegistry`（纯 stdlib SHA-256 校验） → `RiftTableRuntime.catalog` → `resolve_card_on_target()`（战斗结算） & `RiftTableHUD.receive_draw_hud()`（手牌/奖励/检查器渲染）。
5. **卡牌文本重复与冲突根因**：`RiftTableHUD` L4115 直接绘制旧 Pillow 烘焙贴图 `T_CARD_*.uasset`（内含硬编码旧文案 `×2` 与旧数值），而 L4146 检查器又从 `sess.catalog` 读取最新 Release 文本，形成双文本源撕裂。
6. **伤害倍率叠加全链路**（核查确认，严禁重复乘算）：
   ```text
   base_dmg (来自 Release card["damage"])
     + bonus_card_dmg (局内永久强化，教程/初期=0)
     + FIRST_STRIKE_WEAPON_BONUS[weapon_level] (仅每回合首张攻击牌，初期=0)
     + relic_bonus (SWORD_MIND 首张金/火 +4；Phase 4B 调整为首张 +2 且教程局禁用)
     × combo_mult (旧版每牌+0.12；Phase 4B 教程与标准前 2 层锁定 1.0x，消除无脑叠乘)
     × temper_mult (仅由 TEMPER 牌激活，单次消耗)
     × reaction_mult (SHENG ×1.65 或 KE ×1.55，与弱点 ×1.25 严格互斥)
     × broken_mult (破防眩晕 ×1.35)
     × crit_mult (仅特定海克斯激活，初期=1.0)
   → apply_damage_to_enemy (先扣敌方护盾，剩余扣血，下限 0)
   ```
   - `apps/liaozhai_combat_kernel/resolver.py` 已保证 `target_dmg_base` 局部隔离（零 AoE 污染）与反应/弱点互斥，**无需修改受保护内核**。
7. **能量返还与抽牌爆发风险**：`rift_table_game.py:2242` 每回合最多返还 `+1` 反应能量（`reaction_refunds < 1`），无无限循环；但旧版 `CARD_SwiftBlade`（0 费 6 伤抽 1）与 `CARD_Overclock`（0 费抽 2 回 1 费）叠加 `SWORD_MIND` 与过低敌方血量导致首回合清场。Phase 4B 通过新 Release 数值与首战倍率门控彻底根治。
8. **历史回归测试兼容性**：经全量检索，`test_m1_paired_crn_and_statistics.py:107`、`test_m2_ue5_runtime_adapter.py:134` 与 `test_phase3_playable_slice_eval_harness.py:300` 明确校验默认 `data/releases/active_release.json` 为 `rel_m1_copy_aligned_v1`。因此本阶段采用企业级 **Named Release Channel** 方案：`rel_p4_core_rebalance_v1` 作为正式不可变快照存入 `data/releases/snapshots/rel_p4_core_rebalance_v1/`，由原子指针 `data/releases/channels/phase4b_active_release.json` 指向（`previous_release_id="rel_m1_copy_aligned_v1"` 支持一键回滚）；UE 5.9 PIE 默认加载 `phase4b` 通道，历史 M1/M2/Phase 3 测试继续校验 `active_release.json` 零破坏！

---

## 二、T0–T5 渐进式新手教程设计 (`tutorial_controller.py`)

由独立纯 Python 模块 `aegis_tools/tutorial_controller.py` 管理状态机，与战斗状态严格分离：
- **状态枚举**：`NOT_STARTED` | `IN_PROGRESS (T0..T5)` | `COMPLETED` | `SKIPPED`
- **进度持久化**：`ue5_rift_echoes/Saved/AegisForge/tutorial_progress.json`（字段：`status`, `current_stage`, `completed_stages`, `attempts`, `updated_at_utc`；异常退出时下次启动自动回到当前未完成阶段的干净开局，永不锁死）。

| 阶段 | 教学目标 | 场景与敌人配置 | 屏幕可见 UI（极简减法） | 允许操作与引导 | 成功条件 | 失败 / 重试 |
|---|---|---|---|---|---|---|
| **T0：初识战场** | 理解生命、能量 `3/3`、回合与出牌目标 | 单敌 `孤魂纸人 (16 HP, 意图: 攻击 5)`；手牌 `2× 凡铁剑斩(1费6伤)` + `1× 护心符盾(1费6盾)` | 顶部仅显示生命、护盾、能量；隐藏连击、换牌、转象、打铁、海克斯、研发按钮 | 底部单行非遮挡提示卡（位于手牌上方安全区，绝不覆盖敌方血条），点击“开始初战”或直接点击高亮卡牌进入 T1 | 玩家确认战场或选中首张攻击牌 | 无失败条件 |
| **T1：第一次攻击** | 理解攻击牌、能量扣除与伤害结算 | 承接 T0 战场 | 同 T0，高亮 `凡铁剑斩` 与 `孤魂纸人` | 仅允许打出攻击牌（拦截误点结束回合），玩家打出 1 张 `凡铁剑斩` 亲眼看到能量 `3→2` 与纸人血量 `16→10` | `CARD_IMPACT_RESOLVED` 命中敌人且能量减少 | 不可卡死（手牌保证有合法攻击牌） |
| **T2：第一次防御** | 理解敌方意图、护盾与生命值区别 | 纸人仍存活（`10 HP`，头顶红字高亮 `意图：攻击 5`），手牌含 `护心符盾(1费6盾)` | 高亮敌方意图与 `护心符盾`，随后高亮结束回合按钮 | 玩家打出 `护心符盾` 获得 `6` 护盾，再按空格/点铜铃结束回合；亲眼看到 `ENEMY_ACTION_RESOLVED` 护盾吸收 `5` 伤（`英雄掉血=0`） | 玩家叠盾并经历 1 次真实敌方回合攻击且护盾吸收伤害 | 若玩家未叠盾结束回合，提示“注意敌人意图”并允许在 T2 补练 |
| **T3：完整攻防循环** | 理解玩家回合↔敌人回合节奏与攻防取舍 | 承接上局，玩家自主使用攻击与防御牌击败剩余 `10 HP` 纸人 | 解除强制选牌锁，保留极简 HUD | 玩家自主完成攻防循环直至清场 | `孤魂纸人 hp == 0` 触发本战胜利 | 若英雄死亡，弹出“教程重试”一键重开当前 T3 阶段（不进入死锁） |
| **T4：五行相生** | 理解五行印记与 `木生火 ×1.65` 条件收益 | 单敌 `藤影画皮 (24 HP, 无初始印记, 意图: 攻击 6)`；固定起手 `青木生息诀(1费5伤挂木印)` + `离火焚天斩(1费7伤)` + `护心符盾(1费6盾)` | 首次在敌方血条旁亮起印记栏与牌面元素角标 | 提示“先用【木】牌挂木印，再用【火】牌触发木生火×1.65”；玩家实际打出相生反应（`7 → 12 伤 + 5 灼烧`）并击败画皮 | 真实触发 `reaction_kind == "SHENG"` 且击败 `藤影画皮` | 若玩家先打火后打木，局部提示相生顺序，次回合抽回重练；死亡可一键重开 T4 |
| **T5：独立小型遭遇** | 验证玩家独立掌握攻防+意图+五行 | 双敌小型遭遇：`画皮恶鬼 (28 HP, 攻击 7)` + `阴司纸人童 (20 HP, 攻击 5)`；使用标准 8 张重构初始卡组 | 开放抽牌/弃牌查看，**无强制步骤提示**，允许任意合法策略 | 玩家独立完成遭遇战；胜利后标记 `COMPLETED`，弹出进入完整模式（3 流派+10 层路线） | 击败 T5 全部敌人 | 死亡可选择“再试一次 T5”或“跳过教程进入完整模式” |

- **随时跳过入口**：T0–T5 任意阶段顶部右侧固定提供 **`跳过教程 → 完整模式`** 按钮（及快捷键 `F8`），点击后立即持久化 `status="SKIPPED"` 并进入完整 `CLASS_SELECT`。
- **重玩教程入口**：`CLASS_SELECT` 界面左下角提供 **`重温新手教程`** 按钮，可随时重置回 T0。

---

## 三、核心战斗与数值重构方案 (`rel_p4_core_rebalance_v1`)

### 3.1 攻防分离原则与关键数值调整对照

在 **完全不修改 `apps/liaozhai_combat_kernel/resolver.py`** 的前提下，通过发布新不可变快照 `rel_p4_core_rebalance_v1` 重构 24 张卡牌与 5 波敌人数值：

| 卡牌 ID | 中文名 | 旧版 (`rel_m1_copy_aligned_v1`) | 新版 (`rel_p4_core_rebalance_v1`) | 定位与调整理由 |
|---|---|---|---|---|
| `CARD_EmberSlash` | 离火焚天斩 | 1费 `14伤` 0盾 | **1费 `7伤` 0盾** (`MARK_FIRE`, 木生火 `12伤+5灼烧`) | 消除单卡秒杀，突出木生火核心收益 |
| `CARD_ClockShield` | 厚土金钟罩 | 1费 `10伤 12盾` (4.1费超模) | **1费 `0伤 8盾`** (`MARK_EARTH`, 火生土再+8盾) | **严格攻防分离**：改为纯防反核心牌 |
| `CARD_FrostJar` | 玄水寒渊诀 | 1费 `8伤 6盾` | **1费 `4伤 5盾`** (`MARK_WATER` 寒渊减攻30%) | 降为功能性控场微盾牌，不替代纯攻/纯防 |
| `CARD_BronzeArc` | 庚金裂空剑 | 1费 `11伤` + 连锁6 | **1费 `6伤`** + 连锁4 (`CHAIN_6` 保留内核，base 降为 6) | 抑制群体清场过快 |
| `CARD_SwiftBlade` | 青萍疾刺 | 0费 `6伤` 抽1 | **0费 `4伤`** 抽1 (`MARK_METAL`) | 保留 0 费过牌快攻特色但降模 |
| `CARD_AnvilTemper` | 青木生息诀 | 1费 `9伤` 抽1 + 1.5x | **1费 `5伤`** 抽1 + 1.5x (`TEMPER`, 挂木印) | 专注“挂木印 + 蓄力下一击”启动器定位 |
| `CARD_SwordDance` | 万剑归元舞 | 2费 `6×3=18伤` | **2费 `4×3=12伤`** | 配合相生/破防爆发而非裸打碾压 |
| `CARD_GlacierWall` | 玄冥沧澜阵 | 1费 `6全伤 14盾` | **2费 `4全伤 12盾`** (`MARK_WATER_ALL`) | 强群体控场+高盾恢复为 2 费合理代价 |
| `CARD_LavaBurst` | 赤霄天火阵 | 2费 `14全伤` | **2费 `9全伤`** (`MARK_FIRE`) | 群体火伤与单点拉开差异 |
| `CARD_Superconduct` | 太白破军剑 | 2费 `19伤` 抽1 碎盾 | **2费 `12伤`** 抽1 碎盾 | 定位为“破高盾专精重斩” |
| `CARD_PactForge_Storm/Phoenix/Aegis` | 太极言灵三卡 | 1费 `22全伤8盾` / `28伤抽1回1` / `12全伤16盾` | **2费 `12全伤6盾`** / **2费 `16伤抽1`** / **2费 `7全伤12盾`** | 稀有强卡仍具爽感，但需付出 2 费代价 |
| 其余防御/机制卡 | `BaguaMirror`/`JadeRetain`/`HellfireBrand`/`IgniteDouble`/`BloodPactSlash`/`EarthQuake` 等 | 同步按 `1费 ≈ 6~7伤 或 6~8盾` 校准 | 详见 `RELEASE_DIFF_REPORT.md` 逐卡差异表 | 保证 24 卡全部有明确生态位 |

### 3.2 敌人波次曲线与局内倍率收敛
- **第 1 波**（正式模式）：`画皮恶鬼 (38 HP, 攻击 8, 无预置木印，迫使玩家自己挂印或看弱点)` + `阴司纸人童 (28 HP, 攻击 6)` — 总计 `66 HP`、每回合 `14` 伤威胁，杜绝第 1 回合 0 伤秒杀！
- **第 2–5 波**：按渐进曲线校准血量与攻击，配合 `RiftTableRuntime` 在 `phase4b` 通道下收敛 `combo_mult` 步长（`+0.06/牌`, 上限 `1.50x`，教程局锁定 `1.00x`）与 `SWORD_MIND` 遗物加成（`+2` 伤而非 `+4` 伤），彻底消除多重倍率失控。

---

## 四、卡牌动态文本渲染方案 (`RiftTableHUD`)

- **根治 `×2` 烘焙旧文案**：在 `RiftTableHUD` 绘制每张手牌与奖励卡时，保留原纹理上半部国风视觉图标区域（或在卡面下半部绘制统一漆金底板覆盖旧烘焙文字区），再**100% 从当前活跃 Release 的 `card_def` 实时动态渲染**：
  1. 左上角圆形费用角标：`str(eff_cost)`（实时反映费用与藤蔓缠绕 `+1费`）
  2. 顶部居中卡牌名称：`card_def["name_zh"]`（支持中文与 `+` 精炼标识）
  3. 底部属性条：动态拼接真实 `攻 {damage}` / `盾 {shield}` / `抽 +{draw}` / `回能 +{energy_gain}` / `灼烧 +{apply_burn}`
  4. 中下描述区：自动换行绘制 `card_def["desc_zh"]`（含 `×1.65` 与最新数值）+ `ELEM_ZH[eff_elem]` 元素角标
- **纯 Python 格式化辅助函数 `format_card_dynamic_overlay(card_def, ...)`**：可直接在单元测试中验证不同卡牌、不同数值、不同 Release（`rel_m1_copy_aligned_v1` vs `rel_p4_core_rebalance_v1`）、中文与特殊符号、以及 `+1` 精炼升级卡的渲染输出 100% 匹配 Release 真实数据！

---

## 五、六策略 CRN 配对仿真架构 (`six_policy_crn.py`)

- **零伪模拟器原则**：直接实例化真实 `RiftTableRuntime`（通过已有 `_headless_unreal_shim` 提供 UE 值结构体，100% 调用真实 `select_archetype`、`_play_card`、`tick`、`_resolve_card_impact`、`end_player_turn`、`_step_action_queue`、`_step_enemy_turn`、`_on_wave_cleared`、`_pick_reward`、`start_new_run`），通过固定种子 `random.seed(seed)` 注入可复现随机流！
- **六种合法策略 Bot**：
  1. `random_bot`（合法手牌/目标/结束回合纯随机）
  2. `greedy_attack_bot`（优先打最高基础伤害牌，忽视防御）
  3. `greedy_defense_bot`（优先打最高护盾牌，拖回合）
  4. `resource_aware_bot`（优先打 0 费/抽牌/回能并最大化能量利用率）
  5. `enemy_intent_aware_bot`（计算敌方本回合总攻击意图，优先叠够护盾挡伤，剩余能量精准击杀残血敌）
  6. `element_strategy_bot`（结合敌方意图防御 + 主动检索手牌挂印记再打五行相生/相克与破防弱点）
- **配对实验设计**：同一批种子同时运行旧版 `rel_m1_copy_aligned_v1` 与新版 `rel_p4_core_rebalance_v1`，统计胜率、95% Wilson CI、配对差值 Δ、平均回合数、剩余生命、受/造成伤害、能量浪费率、五行联动率、卡牌使用率与失败波次分布，并保存完整原始动作 Trace 样例。

---

## 六、4B.0 兼容性、文件修改计划、风险与工作量审查

- **兼容性结论**：与现有 265 项测试及 6 条受保护路径 **100% 兼容**（零受保护文件修改、零历史 Release 修改、零历史测试断言修改）。
- **计划新增 / 修改的文件**：
  - 新增：`ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/tutorial_controller.py`
  - 新增：`apps/forge_backend/game_data/balance/six_policy_crn.py`
  - 新增：`data/releases/snapshots/rel_p4_core_rebalance_v1/*` & `data/releases/channels/phase4b_active_release.json`（通过 `ContentReleaseManager` 正式发布）
  - 新增：`tests/test_phase4b_tutorial_rebalance_and_dynamic_hud.py`
  - 修改：`runtime_release_adapter.py`（增加可选 `channel` 参数支持，默认行为零变更）、`rift_table_game.py`（接入 `TutorialController`、动态卡面文本渲染、`phase4b` 通道默认加载与平衡收敛参数）、`ue5_rift_echoes/Tools/phase4b_gui_pie_verifier.py`（Phase 4B 专属实机 PIE 验证驱动）
- **预估工作量**：4B.1–4B.5 在本轮完整落地、实机 PIE 验证并交付全部 12 份报告。
- **已知技术注意项**：当前本机存在用户打开的 `UnrealEditor` (PID `24812`)，在 4B.4 执行 UE 5.9 GUI PIE 前需检查进程状态，绝不粗暴强杀用户正在游玩的编辑器（UE 5.9 允许独立带 `-ResX=1280 -ResY=720` 启动干净检验实例或提醒避开锁冲突）。
