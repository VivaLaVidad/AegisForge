# AegisForge Phase 3 — 第三方独立技术审计报告 (`INDEPENDENT_AUDIT_REPORT.md`)

- **审计对象**：`D:\Workspace\AegisForge`
- **审计分支**：`feat/phase3-playable-vertical-slice`
- **基线 HEAD**：`f94b5d2e650edf82f1b277ed178272a7bef9f581`
- **目标地图**：`ue5_rift_echoes/Content/RiftTable/Maps/L_LanruoCourtyard_VS.umap`
- **审计性质**：只读独立技术审计（未修改任何源码、配置、资产、测试或原始证据）
- **最终裁决**：**`PASS WITH LIMITATIONS`**

---

## A. 审计范围与方法

### 已实际检查项
1. **Git 与受保护边界核验**：直接执行 `git status`、`git branch`、`git rev-parse HEAD`、`git diff --stat feat/phase2-m2-ue5-runtime-integration..HEAD`，核验 6 条受保护路径与数据库时间戳。
2. **PIE 证据矛盾深度溯源**：逐行比对 `phase3_gui_pie_evidence.json`、`ue5_rift_echoes/Tools/phase3_gui_pie_demo_driver.py`、`ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/rift_table_game.py`、`apps/liaozhai_combat_kernel/resolver.py` 与实机截图。
3. **AI 关卡生成链审计**：逐字段追踪 `level_brief_lanruo_courtyard.json` → `generated_level_spec.json` → `level_authoring.py` → `lanruo_level_builder.py` → `ue5_scene_build_report.json` → `rift_table_game.py`。
4. **截图与视频独立核验**：检查 6 张 PNG 的分辨率、SHA-256 去重与真实像素内容，使用 `ffmpeg` 探测 `demo_lanruo_courtyard_pie.mp4` 的编码、帧率、时长与生成机制。
5. **自动化测试独立复跑与边界审计**：独立运行 `python -m pytest tests/ -v --tb=short`，并逐项审查 `tests/test_phase3_playable_slice_eval_harness.py` 的 34 项测试实现。
6. **Windows 打包日志复核**：审查 `PACKAGING_VERIFICATION.md` 中的 `RunUAT.bat` 原始日志与 UE 5.9 插件配置推导。
7. **UE5.9 环境进程检查**：检查当前无运行中的 `UnrealEditor` 进程。

### 未完成 / 阻塞项
- **真人 GUI PIE 人工试玩验证**：标记为 **`BLOCKED / NOT_VERIFIED`**。原因：当前审计运行在无真人鼠标/键盘交互终端的自动化会话中，按审计纪律严禁通过脚本篡改内部变量伪造人工操作，因此无法完成真人手操验证。

---

## B. Git 与资产基线

| 检查项 | 实际命令 / 证据 | 结果 |
|---|---|---|
| 当前分支 | `git branch --show-current` | `feat/phase3-playable-vertical-slice`（匹配） |
| 当前 HEAD | `git rev-parse HEAD` | `f94b5d2e650edf82f1b277ed178272a7bef9f581`（匹配） |
| 工作区状态 | `git status --short` | 审计开始时完全干净（无未提交修改） |
| 地图文件与 SHA-256 | `L_LanruoCourtyard_VS.umap` | `127,229 bytes`，`b7377b2e77587cfa324d41bed63db6d86bbc9682e4ec2c5e39c10aafc1cbbe09`（与原报告一致） |
| 受保护路径 diff | `git diff --stat feat/phase2-m2-ue5-runtime-integration..HEAD -- apps/liaozhai_combat_kernel/ apps/forge_backend/agents/config_gen_graph.py data/releases/ data/canonical/ ue5_rift_echoes/RiftEchoes.uproject ue5_rift_echoes/Content/RiftTable/Maps/L_RiftTable_Main.umap` | **0 行差异**（退出码 `0`） |
| 数据库文件 | `Get-Item data\aegisforge_dev.db` | `172,032 bytes`，`LastWriteTime: 2026/12/13 15:27:56`（未变更） |

---

## C. PIE 证据矛盾调查（第一优先级）

### 1. 矛盾现象
`phase3_gui_pie_evidence.json` 中存在两处表面矛盾：
1. `summary.ember_play` 与 `events[4].extra.ember_play` 显示：`hp_before: 34, hp_after: 34, burn_stacks: 0`；但同一事件 `events[4].extra.enemies` 中 `画皮恶鬼` 却为 `hp: 0, burn: 5`。
2. `summary.hero_hp_before_enemy_turn` 为 `null`，而 `summary.hero_hp_after_enemy_turn` 为 `90`。

### 2. 源码调用链还原
`输入操作 (driver) → sess._play_card() → self.flying_card (0.16s 飞行动画) → tick 循环触发 self._resolve_card_impact() → apps/liaozhai_combat_kernel/resolver.py::resolve_card_on_target() → _sink 回调 self._damage_enemy() → 更新 enm["hp"] / enm["burn_stacks"]`

关键源码位置：
- **驱动出牌与错误采样**：`ue5_rift_echoes/Tools/phase3_gui_pie_demo_driver.py` L279–286（`p == 55`）：调用 `sess._play_card(ember_idx, tgt)` 后，**在同一帧同步读取** `tgt["hp"]` 和 `tgt.get("burn_stacks", 0)`。
- **异步飞行结算**：`rift_table_game.py` L1929–2047（`_play_card`）：出牌时**不立即扣血**，而是设置 `self.flying_card = {..., "duration": 0.16}`（L2040–2047）。
- **真实伤害与灼烧写入**：`rift_table_game.py` L3059–3072（tick 回调）：0.16s 飞行结束后调用 `self._resolve_card_impact(card_data, target_enm)`（L2049），进而在 L2166 调用共享战斗核 `resolve_card_on_target()`，通过 `_sink`（L2156–2161）调用 `self._damage_enemy()` 真实扣减 `enm["hp"]` 并写入 `enm["burn_stacks"]`。
- **敌方回合被跳过**：`phase3_gui_pie_demo_driver.py` L290–328（`p == 6` 和 `p == 65`）：`p == 6`（ts=56.22s）打出第二张牌后记录 `05_pie_combat_action`；随后第二张牌在 1.2s 内结算清场触发 `_on_wave_cleared()`，将 `sess.phase` 切换为 `HEX_CHOICE` 并给英雄回血（`80 → 90`）。因此到达 `p == 65`（L324 `if sess.phase == "PLAYER_TURN":`）时条件为 `False`，`_STATE["hero_hp_before_enemy_turn"]` **从未赋值**（保持 `null`），`sess.end_player_turn()` **从未被调用**。

### 3. 根因裁决
- **矛盾一（`ember_play` 数值无变化）**：**已查明根因——事件记录器同步采样时机错误**。真实 PIE 中 `CARD_EmberSlash` **确实进入真实出牌逻辑并调用了共享战斗核完成伤害与灼烧结算**，证据包括：`events[4].extra.enemies` 显示画皮恶鬼 `hp: 0, burn: 5`、`combo_mult: 1.32`（触发反应连击）、以及实机截图 `05_pie_combat_action.png` 中画皮恶鬼已阵亡消失、阴司纸人童血条真实降至 `8/22`、英雄护盾变为 `12`。
- **矛盾二（敌方回合前 HP 为 `null`）**：**已查明根因——实机 PIE 演示首轮即清场，从未进入敌方回合**。因此，**敌方反击、护盾吸收、玩家掉血及致死流程在真实 GUI PIE 中完全未被验证**。

---

## D. AI 关卡生成真实性（Brief → Spec → Builder → UE5 映射矩阵）

| Brief / Spec 字段 | 中间处理函数 | Builder 消费位置 (`lanruo_level_builder.py`) | 创建的 UE5 对象 | 是否影响实际游戏行为 | 审计结论 |
|---|---|---|---|---|---|
| `scene_bounds` | `plan_level_from_brief` / `validate_level_spec` | **未消费**（`TABLE_Playmat` 尺寸在 L151 硬编码为 `(14.4, 9.2, 1.0)`） | 无直接动态尺寸映射 | 否（仅参与 JSON 边界校验） | **PARTIALLY_VERIFIED** |
| `player_spawn` | `plan_level_from_brief` / `validate_level_spec` | L209–231 | `HERO_PAWN` + `PED_HERO` | **是**（`rift_table_game.py:448` 绑定 `HERO_PAWN`） | **VERIFIED** |
| `enemy_spawns` | `plan_level_from_brief` / `validate_level_spec` | L234–257（Slot 0/1 来自 Spec；Slot 2 在 L260–270 硬编码） | `ENEMY_SLOT_0/1` + `PED_ENEMY_0/1` | **部分**（位置/立绘来自 Spec，但波次敌人数量与数值来自 M1 Release） | **PARTIALLY_VERIFIED** |
| `interaction_points` | `plan_level_from_brief` / `validate_level_spec` | L329–341 | `ACT_ForgeAnvil`, `ACT_EndTurnBell`, `PROP_DeckStack`, `ACT_RewardAltar`, `ACT_ExitGate` | **部分**（仅 `ACT_ForgeAnvil`、`ACT_EndTurnBell` 在 `rift_table_game.py:461-462` 有交互绑定，其余 3 个仅视觉展示） | **PARTIALLY_VERIFIED** |
| `region_definitions` | `plan_level_from_brief` / `validate_level_spec` | L194–206 | 4 个 `REG_*` 无碰撞底座标记 | 否（纯可视化锚点，无运行时区域逻辑） | **PARTIALLY_VERIFIED** |
| `encounter_config` | `plan_level_from_brief` / `validate_level_spec` | **未消费** | 无 | 否（运行时直接读取 M1 Release 波次） | **NOT_VERIFIED / 仅校验** |
| `reward_config` | `plan_level_from_brief` / `validate_level_spec` | **未消费**（`CARD_REWARD_0..3` 在 L316 硬编码为 `range(4)`） | 无 | 否（奖励逻辑在 `rift_table_game.py` 中独立控制） | **NOT_VERIFIED / 仅校验** |
| `props` | `plan_level_from_brief` / `validate_level_spec` | L344–360 | 8 个 `PROP_*` 静态网格体 | 否（视觉场景装饰） | **VERIFIED** |
| `asset_references` | `validate_level_spec` (`CHK_10`) | 间接消费（各子对象资产路径） | 对应 StaticMesh / Material | 是（确保资产真实存在） | **VERIFIED** |
| `validation_constraints` | `validate_level_spec` | L78–84（建图前校验） | 无 | 仅 JSON 级校验，**未对最终 UE5 场景 Actor 做二次校验** | **PARTIALLY_VERIFIED** |

**57 个 Actor 构成核验**：其中 **23 个**由 Spec 动态驱动（4 区域 + 2 玩家 + 4 敌人 + 5 交互点 + 8 道具），其余 **34 个**为 Builder 固定模板硬编码（场地/背景、Boss 预留槽、VFX、水晶、手牌/奖励槽、相机/灯光/雾效）。

---

## E. 游戏实际运行能力分层

- **实际 GUI PIE 已验证**：UE 5.9 打开 `L_LanruoCourtyard_VS`、进入 PIE、择道（`CLASS_SELECT`）、第 1 波战斗初始化、M1 `CARD_EmberSlash` 实时检查器显示、打出 `CARD_EmberSlash` 与 `CARD_ClockShield` 触发真实伤害/护盾/连击与敌人阵亡、第 1 波清场进入 `HEX_CHOICE`（Lv.2 三选一）、程序化调用 `start_new_run(open_class_select=True)` 重置状态。
- **自动化测试已验证（纯 Python，非 UE5）**：`LevelSpec` 10 项确定性校验与故障注入、Bounded Repair 与回滚、`resolve_card_on_target` 五行相生/弱点伤害与灼烧结算、M1 Release 加载与哈希校验。
- **只有源码证据**：`rift_table_game.py` 中的 `end_player_turn()`、`_step_enemy_turn()` 敌方反击扣盾扣血、多波次推进至完整 `VICTORY` 结算、`DEFEAT` 失败结算。
- **尚未验证**：**真实 GUI PIE 中的敌方回合反击、玩家受伤/致死 (`DEFEAT`)、整场 5 波通关 (`VICTORY`)、真人鼠标/键盘实操体验、Windows 独立 `.exe` 运行**。

---

## F. 截图与视频检查

| 文件 | 尺寸 / 参数 | SHA-256 前16位 | 独立视觉核验结果 | 能证明 / 不能证明 |
|---|---|---|---|---|
| `01_scene_lanruo_courtyard.png` | `2032×1273`, 3.86 MB | `8b1cb8faef2b2d80` | 真实 UE5 编辑器视口，兰若古寺水墨背景、八卦桌、角色立绘、铁砧、铜铃、灯笼清晰无遮挡 | **能**：场景真实生成；**不能**：PIE 运行态 |
| `02_pie_class_select.png` | `2560×1528`, 2.11 MB | `ea6f642517be75ad` | 真实 UE5 PIE 择道界面，无重复帧 | **能**：进入 PIE 与初始流派选择 |
| `03_pie_wave1_combat.png` | `2560×1528`, 4.06 MB | `4ea67aaec17737ef` | 真实 UE5 PIE 第 1 波战斗，双敌人满血（34/34、22/22） | **能**：波次初始化与 M1 数据展示 |
| `04_pie_card_hover_emberslash.png` | `2560×1528`, 4.06 MB | `c09a0c66d85cc3b3` | 清晰展示 `离火焚天斩 (CARD_EmberSlash)` 检查器、`预计造成 23 伤 ★木生火×1.65` 与 `Release:rel_m1_copy_aligned_v1` | **能**：卡牌检查器与伤害预测 UI |
| `05_pie_combat_action.png` | `2560×1528`, 4.13 MB | `79db3a52e1520535` | **画皮恶鬼已消失（阵亡）**，**阴司纸人童血条降至 `8/22`** 并挂 `[土印]`，英雄**护盾 12**、连击 `×1.44` | **能**：卡牌出牌真实改变了敌人状态与英雄护盾；**不能**：敌方反击 |
| `06_pie_combat_result.png` | `2560×1528`, 2.23 MB | `9a7c625408f341a8` | 展示 `HEX_CHOICE`（Lv.2 海克斯三选一），生命 `90/90` | **能**：第 1 波清场触发升级选择；**不能**：最终 `VICTORY` 或 `DEFEAT` 终态 |
| `demo_lanruo_courtyard_pie.mp4` | `1280×720`, H.264, `3 fps`, `13.33s`, 1.20 MB | — | 40 帧稀疏关键帧拼接（0.45s 间隔抓帧 + 前 4 帧静态重复），非流畅连续录屏 | **能**：UE5 GPU 实机流程缩略；**不能**：流畅手感、敌方回合与完整胜负结算 |

---

## G. 自动化测试独立复跑与覆盖边界

- **执行命令**：`python -m pytest tests/ -v --tb=short`
- **退出码**：`0`
- **结果**：**`260 passed, 0 failed, 0 skipped`**（耗时 `105.60s`）
- **`tests/test_phase3_playable_slice_eval_harness.py`（34 项）覆盖边界审计**：
  - **全部 34 项均为纯 Python 测试，0 项运行真实 UE5**。
  - **真实有效覆盖**：Test 01–21（资产存在性、10 项 Spec 校验、11 项故障注入、Bounded Repair 与回滚）、Test 22–27 & 29 & 32–33（真实调用 `liaozhai_systems` 与 `liaozhai_combat_kernel/resolver.py`）。
  - **严重虚标 / 自证算术测试（关键发现）**：
    - `test_eval_28`（敌方攻击吸收护盾）：**未调用任何业务函数**，仅 5 行局部整数减法断言。
    - `test_eval_31`（英雄生命归零触发 `DEFEAT`）：**未调用任何业务函数**，仅 4 行局部循环减法断言。
    - `test_eval_34`（重开重置状态）：**未调用 `start_new_run()`**，仅局部 `dict.update()` 断言。
    - `test_eval_30`（胜利与奖励结算）：伤害调用了 `resolve_card_on_target`，但奖励结算仅为 `65 + spec.reward_config.victory_gold` 局部加法，未调用游戏奖励函数。

---

## H. Windows 打包复核

- **实测结果**：`RunUAT.bat BuildCookRun` 退出码 `1`，首个真实错误为 `System.IO.DirectoryNotFoundException: Could not find a part of the path '...\Binaries\Win64\RiftEchoesEditor.target'`（因工程无 C++ `Source/` 但启用了 `SmartObjects` 插件）。
- **架构限制推导**：核验 `PythonScriptPlugin.uplugin`（`Type: UncookedOnly`）与 `RiftEchoes.uproject`（`AegisForgeTools` `TargetAllowList: ["Editor"]`）确认属实——当前 Python 玩法层无法被打包进独立 Win64 `.exe`。
- **结论**：独立 Windows `.exe` **未交付（BLOCKED）**；Phase 4 C++/Sidecar 方案仅为架构建议，尚未经实际构建验证。

---

## I. 问题清单（按严重度排序）

- **P0（高危/核心验收缺口）**：
  1. **实机 PIE 与自动化测试均未真正验证“敌方回合反击”与“DEFEAT/完整 VICTORY 终态”**：PIE 演示首轮清场跳过了 `end_player_turn()`；而单测 `test_eval_28`、`test_eval_31`、`test_eval_34` 为未调用业务代码的局部算术自证。
  2. **真人 GUI PIE 人工验证缺失**：当前仅有程序化驱动脚本演示，缺乏真实玩家鼠标/键盘交互验证。
- **P1（中危/工程与数据流缺陷）**：
  1. **PIE 证据采集器采样时机 Bug**：`phase3_gui_pie_demo_driver.py` 在异步 `flying_card` 结算前同步读取 HP/burn，导致证据 JSON 自相矛盾（`hp_after=34` vs `enemies.hp=0`）。
  2. **LevelSpec 部分字段未贯通运行时**：`encounter_config`、`reward_config`、`scene_bounds` 未被 Builder 或 `rift_table_game.py` 消费；5 个交互点中有 3 个（`ACT_RewardAltar`、`ACT_ExitGate`、`PROP_DeckStack`）无运行时交互逻辑。
- **P2（低危/体验与交付限制）**：
  1. **演示视频为 3 FPS 稀疏关键帧拼接**，无法体现真实操作流畅度。
  2. **Windows 独立 `.exe` 受 UE5 Python 架构限制阻塞**（已诚实声明）。

---

## J. AC-01 至 AC-15 独立重新裁决

| 编号 | 原报告状态 | 独立审计状态 | 证据 | 缺口 |
|---|---|---|---|---|
| **AC-01** | PASS | **VERIFIED** | 6 张 UE5.9 实机截图 + `phase3_gui_pie_evidence.json` | 无 |
| **AC-02** | PASS | **PARTIALLY_VERIFIED** | 57 个 Actor 与实机场景截图 | 5 个交互点中仅 2 个（铁砧/铜铃）有真实交互绑定，其余 3 个仅展示 |
| **AC-03** | PASS | **PARTIALLY_VERIFIED** | PIE 走通择道→出牌→清场→海克斯选择→程序重开 | 缺少真人手操、敌方回合与完整多波次胜负闭环 |
| **AC-04** | PASS | **VERIFIED** | `04`/`05` 截图 + 源码调用链 + `enemies` 快照证明出牌真实触发 `resolver.py` 扣血/加盾 | 驱动日志 `ember_play` 字段因同步采样时机错误记录失真 |
| **AC-05** | PASS | **PARTIALLY_VERIFIED** | 实机 PIE 证明敌人受击掉血/阵亡 | **敌方回合反击在实机 PIE 中未触发，且 `test_eval_28` 未调用真实业务代码** |
| **AC-06** | PASS | **PARTIALLY_VERIFIED** | 实机 PIE 证明第 1 波清场进入 `HEX_CHOICE` | 未在实机或真实业务测试中验证 `DEFEAT` 及整场 `VICTORY` 终态（`test_eval_31` 为伪测试） |
| **AC-07** | PASS | **VERIFIED** | `level_brief` → `generated_level_spec.json` 完整结构化输出 | 无（确定性受控模式已诚实说明） |
| **AC-08** | PASS | **PARTIALLY_VERIFIED** | Builder 消费 Spec 创建 23 个动态 Actor 并保存 `.umap` | `scene_bounds`/`encounter_config`/`reward_config` 未被消费，34 个 Actor 硬编码 |
| **AC-09** | PASS | **PARTIALLY_VERIFIED** | 10 项 JSON 确定性校验 + 11 项故障注入单测通过 | 仅校验 Spec JSON，未对最终 UE5 场景 Actor 做二次校验 |
| **AC-10** | PASS | **VERIFIED** | Harness 回滚单测 + Builder 字节回滚与官方地图保护源码 | 无 |
| **AC-11** | PASS | **PARTIALLY_VERIFIED** | 独立复跑 `260 passed, 0 failed`（exit 0） | `test_eval_28/31/34` 存在未调用业务函数的自证断言，覆盖边界被夸大 |
| **AC-12** | PASS | **PARTIALLY_VERIFIED** | 真实 UE5.9 D3D12 GUI PIE 自动驱动完成并产出 6 张真机截图 | 缺乏真人鼠标/键盘交互验证，且自动驱动未覆盖敌方回合 |
| **AC-13** | PASS | **VERIFIED** | 真实 `RunUAT.bat` 退出码 1 日志 + UE5.9 插件架构根因核验 | 独立 `.exe` 未交付（符合 AC-13“或给出明确阻塞证据”条款） |
| **AC-14** | PASS | **PARTIALLY_VERIFIED** | `demo_lanruo_courtyard_pie.mp4` 存在且可解码（1280×720, 13.33s） | 3 FPS 稀疏关键帧拼接，不含敌方行动与终态结算 |
| **AC-15** | PASS | **VERIFIED** | 独立 `git diff` 核验 6 条受保护路径 0 行变更，DB 未改动 | 无 |

---

## K. 最终裁决

**最终裁决：`PASS WITH LIMITATIONS`**

**核心验收问题回答**：
> **“一个真实玩家能否打开 UE5.9，进入兰若寺荒庭，使用卡牌改变敌人真实状态，面对敌人的真实反击，并完成一场胜利或失败流程？”**

- **已证实部分**：UE 5.9 能够打开 AI 参与生成的兰若寺荒庭地图，进入真实 PIE，打出 M1 `CARD_EmberSlash` 等卡牌并通过共享战斗核真实改变敌人血量、灼烧状态与英雄护盾，直至清空第 1 波进入升级海克斯选择。
- **未证实部分**：**敌方回合真实反击、玩家受伤与 `DEFEAT` 终态、完整 5 波 `VICTORY` 终态、以及真人鼠标/键盘实操体验均尚未被实机或有效业务测试证明**；同时存在部分单元测试自证算术（未调用业务函数）和 `LevelSpec` 运行时配置未完全贯通的工程缺口。因此不能给予无保留 `PASS`，裁定为 **`PASS WITH LIMITATIONS`**。
