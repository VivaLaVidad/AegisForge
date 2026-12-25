# AegisForge Phase 4A — 全面只读工程与游戏系统审计报告 (`PHASE4_AUDIT_REPORT.md`)

> **审计性质**：严格只读审计（未修改任何源码、游戏数据、UE5 资产、数据库或 Git 历史）。所有状态、行号、资产数与公式均为 2026-12-17 现场实测值。

---

## 1. 真实 Git 与运行环境基线

| 检查项 | 现场实测结果 | 备注 |
|---|---|---|
| 项目目录 | `D:\Workspace\AegisForge` | 已确认 |
| 当前分支 | `feat/phase3-playable-vertical-slice` | 保持自 Phase 3.1 |
| 当前 HEAD | `58b3cfb8adcc45d46d682413eca8e22d0f9e77d3` | Phase 3.1 最新提交 |
| 工作区状态 | `M ue5_rift_echoes/Config/DefaultEngine.ini` | 项目所有者刚启动 UE 5.9 试玩时，引擎自动写入临时 `AndroidFileServer` SecurityToken；本只读阶段未擅自清理 |
| 最近 6 次提交 | `58b3cfb`, `05c4819`, `61c0739`, `d96417a`, `f94b5d2`, `08d28db` | Phase 3 与 3.1 历史完整 |
| Python 环境 | `Python 3.12.7` (`D:\Python1\python.exe`) | pytest `8.4.2` |
| 现有测试规模 | `265 tests collected in 6.23s` | Phase 3.1 全量实测 `265 passed, 0 failed, 0 skipped`（均属纯 Python 测试，不等同 UE5 实机测试） |
| FastAPI (`:8080`) | `PORT_8080_LISTENING=NONE` | 当前未运行 |
| UE 5.9 进程状态 | `UnrealEditor` (PID `24812`) 正在运行 | 项目所有者刚从桌面快捷方式打开试玩 |
| 数据库状态 | `data/aegisforge_dev.db` (`172,032 bytes`, `LastWriteTime: 2026/12/13 15:27:56`) | 未变更 |
| 活跃 M1 Release | `rel_m1_copy_aligned_v1` (`manifest_sha256: 8f58cb6b181531e1...`) | 24 卡 / 5 波 10 妖魔 / 4 奇遇 |
| UE 5.9 资产总数 | `388` 个 `.uasset`/`.umap` 文件 | 分布于 `RiftTable/` (200+)、`Characters/Mannequins/` (119)、`AegisForge/` (38)、`RiftTable/KayKit/` (22) |

---

## 2. Phase 3.1 历史证据复核结论

已读取并尊重 `artifacts/phase3_1/` 下全部 6 份历史报告，核心事实如下：
- **已验证能力**：UE 5.9 GUI PIE 事件驱动验证了卡牌异步结算（`CARD_IMPACT_RESOLVED`）、敌方回合护盾吸收（`ENEMY_ACTION_RESOLVED`）、炼狱 5 劫 7 回合自然 `DEFEAT`（`RUN_DEFEAT`）、死后非法操作阻断、`start_new_run()` 完整状态重置、第 1 波 `+45` 铜钱奖励（`WAVE_CLEARED`）。
- **明确已知局限**：
  1. `VICTORY` 实机演示通过直接切入 `act_map[-1][0]` 并赋 `weapon_level=5, bonus_card_dmg=40` 实现，**不代表完整自然通关**。
  2. 265 项 pytest 均为纯 Python 测试，**不能冒充 UE 5.9 实机测试**。
  3. 独立 Win64 `.exe` 受 UE 5.9 `PythonScriptPlugin` (`Type="UncookedOnly"`) 与 `AegisForgeTools` (`TargetAllowList=["Editor"]`) 限制仍为 **BLOCKED**。
  4. 尚未接入真实联网 LLM 完成“自然语言 → 内容生成 → 校验 → 审批 → Release → UE5 实装”端到端闭环。
  5. **真人试玩反馈已正式抵达**（见 Phase 4 任务第 2 节），暴露出当前最致命的四个产品级短板：**新手体验过载、数值严重膨胀过简单、流程单一重复、视听资产复用与占位严重**。

---

## 3. 核心游戏系统与数值数学审计

### 3.1 系统模块现状总览

| 模块路径 | 行数 | 当前职责 | 审计发现 |
|---|---:|---|---|
| `ue5_rift_echoes/.../aegis_tools/rift_table_game.py` | 4,633 | 游戏主运行时 + 战斗状态机 + 12+ 子系统 + 输入处理 + 1,000 行 Canvas HUD + GameMode | **严重单体化（God Object）**；单文件耦合全部状态、规则、动画、HUD 渲染、HTTP 调用，导致新手精简与机制解耦困难 |
| `apps/liaozhai_combat_kernel/resolver.py` | 321 | 共享纯 Python 伤害、五行相生(`×1.65`)/相克(`×1.55`)/弱点(`×1.25`)/破防(`×1.35`)、灼烧结算 | **受保护路径**；公式清晰确定，但缺少“基础教程模式简化开关”与多策略敌人意图内核 |
| `ue5_rift_echoes/.../aegis_tools/liaozhai_systems.py` | 218 | 3 流派初始牌组、6 劫难倍率、10 层地图 DAG、黑市与升级 | 开局直接暴露 3 流派 + 6 劫难；初始卡组 8 张已含 4 种元素与高模攻击防御双效卡 |
| `ue5_rift_echoes/.../aegis_tools/level_authoring.py` | 1,170 | `LevelSpec` Schema、确定性规划器、10 项校验、Bounded Repair Harness | 目前仅确定性模板规划（无真实 LLM）；`LevelSpec` 尚未包含敌人行为模式、多阶段 Boss 规则、音频状态表、教程步骤定义 |
| `ue5_rift_echoes/.../aegis_tools/lanruo_level_builder.py` | 486 | 读取 `LevelSpec` 在 UE 5.9 构建 `.umap` | 仅动态驱动 23/57 Actor，其余 34 个固定硬编码；全 5 波共享单一兰若寺背景与单一光照配置 |
| `apps/forge_backend/services/balance_auditor.py` & `game_data/balance/crn_simulator.py` | 505 / 549 | 单策略 CRN 平衡仿真 | **存在严重“仿真-实机战力鸿沟”**（见 3.2 节） |
| `apps/forge_backend/copilot/` | 3,457 | Phase 1.5 生产级编排器、SQL CAS 状态机、L0-L4 Policy、Approval、Idempotency、Trace | **工程质量最高的可复用底座**，但尚未与真实 LLM Provider 和游戏内容生产工作流打通 |
| `apps/forge_backend/game_data/` | 2,175 | M1 严格实体 Schema、Canonical Loader、不可变 Release Snapshot 与回滚 | 架构扎实，可直接承接 Phase 4 新版本 Release（不覆盖历史 `rel_m1_copy_aligned_v1`） |

### 3.2 数值膨胀与“随便点就能赢”的数学根因

现场核验 `data/canonical/card_catalog.json`（24 张卡）与 `data/canonical/liaozhai_bestiary.json`（5 波 10 妖魔），定位出 **4 重叠加膨胀**：

1. **单卡模型超标 2.5× ~ 4×（以经典构筑肉鸽 1 费 = 6 伤 / 5 盾为行业参考基线）**：
   - `CARD_EmberSlash`（1 费）：`14 伤 + 挂火印 + 触发木生火×1.65 + 5 灼烧`（纯基础伤害即达基线 2.33 倍）。
   - `CARD_ClockShield`（1 费）：**`10 伤 + 12 盾 + 挂土印`**（同时等于 1.7 张打击 + 2.4 张防御 = **4.1 费价值压缩进 1 费**！导致攻防选择彻底丧失张力）。
   - `CARD_GlacierWall`（1 费）：`6 全体伤 + 14 盾 + 全体水印`（总价值超过 4 费）。
   - `CARD_SwiftBlade`（0 费）：`6 伤 + 抽 1 牌 + 挂金印`（0 费无代价过牌+叠连击）。
   - `CARD_PactForge_Phoenix`（1 费）：`28 伤 + 抽 1 + 回 1 费`（等于 0 费打 28 伤还过牌）。
2. **第 1 波敌方总血量过低，首回合即被秒杀**：
   - 第 1 波总血量仅 `34 + 22 = 56 HP`，且开局强行预置 `画皮恶鬼` 身带 `[木印]`。
   - 剑修起手有 `SWORD_MIND`（首张金/火牌 `+4 伤`）+ `combo_mult`（每张牌 `+0.12`）+ 反应回 `+1 能量`：
     - 第 1 张 `CARD_EmberSlash`：`(14 + 4) × 1.12 × 1.65 = 33.26 ≈ 34 伤`，**1 张 1 费卡直接秒杀满血画皮恶鬼并返还 1 能量**（能量仍为 `3/3`）！
     - 第 2 张 `CARD_ClockShield`：`10 × 1.44 = 14 伤` 打残纸人童（`22 → 8`）并获 `+12` 护盾（纸人童攻击仅 `5`）。
     - 第 3 张 `CARD_SwiftBlade`（0 费）：`6 × 1.56 = 9 伤` 直接清场！
   - **结论**：玩家在 **第 1 回合 0 掉血、剩余 2 点能量** 即可清完第 1 波，甚至来不及看懂“敌人意图”、“护盾挡伤”和“结束回合”！
3. **6 套独立局内战力倍率未纳入仿真，造成“仿真 52% vs 实机碾压”脱节**：
   - `balance_auditor.py` 仅跑单一种贪心策略，且**未模拟**局内实装的：海克斯三选一（如 `HEX_ECHO` 双重施法、`HEX_LETHAL_TEMPO` 连击上限 `×10`）、八卦三才阵自动连爆、画皮夺舍 0 费大招 (`[Q]`)、升级瞬间回血 +20 / 上限 +10、八卦换牌+5盾 (`[V]`)、铁砧大招 (`[E]`)。
   - 因此旧仿真报告的“52% 胜率”严重低估实机玩家战力，也未测试“随机瞎点策略 Bot”的通关率。
4. **攻防决策真空**：
   - 24 张卡中 `6` 张同时自带高攻+高盾，且仅 `3` 张纯防御牌（`BaguaMirror`, `JadeRetain`, `FlowingWater`），玩家几乎不需要在“进攻抢杀”与“防御保命”之间做取舍。
