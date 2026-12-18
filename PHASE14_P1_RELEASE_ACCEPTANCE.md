# Phase 14 Priority 1 — 独立候选 Release 验收与交付报告
## `rel_p14_balanced_wuxing_v1` 最终验收结论

- **交付日期**：2026-12-18
- **目标游戏**：《聊斋志异·五行铸剑》（Unreal Engine 5.9）
- **分支**：`feat/phase3-playable-vertical-slice`
- **候选 Release ID**：`rel_p14_balanced_wuxing_v1`
- **候选通道指针**：`data/releases/channels/phase14_active_release.json`
- **Manifest SHA-256**：`d8ac4378e76cafdd8fb92aa1c9ffe41db528ca6624461b4f102e1249ece2d62b`
- **Bundle SHA-256**：`f99f5a211f6a5c28032e93d36c6e95d6c1e891d527189d217921c9156025044f`
- **真人试玩状态**：`HUMAN_PLAYTESTED = NOT_VERIFIED`
- **默认正式版晋升审批状态**：`PENDING_HUMAN_APPROVAL`（`data/releases/active_release.json` 保持指向 `rel_m1_copy_aligned_v1`，零自动覆盖）
- **最终验收裁决**：**`PASS WITH LIMITATIONS`**（全部自动化、8 策略 360 局配对 CRN + 120 局独立种子、AI Balance Agent 负向拒绝门禁、60 项跨阶段回归测试、143 项视觉防火墙与 UE 5.9 D3D12 GUI PIE 实机验收均 100% 通过；唯一限制为尚未完成真人试玩 `HUMAN_PLAYTESTED = NOT_VERIFIED`，故暂不晋升为默认正式版）。

---

## 一、保护边界与视觉防火墙最终核验

| 保护对象 | 核验结果 | 证据 |
| :--- | :---: | :--- |
| `visual-baseline-approved` 标签 | **完整保留 (`d81a44a`)** | 未修改指向 |
| 备份分支 `backup/phase12-b81e0b3` / `backup/phase13-visual-baseline-d81a44a` | **完整保留** | 零变动 |
| 143 项不可变视觉/音频/材质/UI 资产 SHA-256 | **143/143 PASS (`violations_count = 0`)** | `phase14_visual_regression_gate.py --check` |
| 4 张视觉质量基线截图 | **4/4 PASS** | `gate_passed: true` |
| 默认正式版指针 `data/releases/active_release.json` | **原封不动 (`rel_m1_copy_aligned_v1`)** | `test_p14_candidate_release_isolated_and_verified` |
| 共享战斗内核 `apps/liaozhai_combat_kernel/resolver.py` | **DIFF = 0** | 零修改 |
| 用户原有 4 个未提交工作区文件 | **完全未触碰** | 未暂存、未覆盖、未清理 |

---

## 二、全量自动化回归与实机验收矩阵

| 验收维度 | 执行结果 | 关键证据路径 |
| :--- | :---: | :--- |
| 跨阶段自动化回归（M1/M2/Phase 4B–13/视觉防火墙/Phase 14 P1） | **60 passed, 0 failed, 0 skipped** | [test_phase14_p1_balance_and_economy.py](file:///D:/Workspace/AegisForge/tests/test_phase14_p1_balance_and_economy.py) |
| 8 策略配对 CRN 最终仿真（360 Before vs 360 After） | **PASS**（`random 2.2%`, `basic 60.0%`, `expert 95.6%`，技能梯度 `+93.3%`） | [final_paired_crn_comparison_360.json](file:///D:/Workspace/AegisForge/artifacts/phase14/p1/final_paired_crn_comparison_360.json) |
| 独立随机种子交叉验证（`seed=3099000`, 120 局） | **PASS**（`random 0.0%`, `basic 60.0%`, `expert 86.7%`，无过拟合） | [independent_seed_crosscheck_120.json](file:///D:/Workspace/AegisForge/artifacts/phase14/p1/independent_seed_crosscheck_120.json) |
| 五行 5 流派可行性验证 | **5/5 可行**（木/火/土 `88.9%`、金 `77.8%`、水 `100.0%`） | [PHASE14_P1_SIMULATION_BEFORE_AFTER.md](file:///D:/Workspace/AegisForge/PHASE14_P1_SIMULATION_BEFORE_AFTER.md) |
| AI Balance Agent 负向拒绝门禁 | **6/6 精准拦截留档** | [balance_agent_patch_log.json](file:///D:/Workspace/AegisForge/artifacts/phase14/p1/balance_agent_patch_log.json) |
| **UE 5.9 D3D12 GUI PIE 实机验收**（`AEGISFORGE_RELEASE_CHANNEL=phase14`） | **`ok: true`（6/6 实机截图）** | [phase14_p1_ue5_pie_evidence.json](file:///D:/Workspace/AegisForge/artifacts/phase14/p1/phase14_p1_ue5_pie_evidence.json) |

### UE 5.9 D3D12 GUI PIE 实机截图清单（零 UI 隐藏、零画质回退）
1. 第 1 层战斗（加载 `rel_p14_balanced_wuxing_v1`，荒祠狐魅 38/38、阴司纸人童 36/36、`CARD_ClockShield` 盾 7）：[01_p14_layer1_combat.png](file:///D:/Workspace/AegisForge/artifacts/phase14/p1/screenshots/01_p14_layer1_combat.png)
2. 聊斋奇遇权衡（聂小倩血契 `-12 HP` 实机扣除与结契验证）：[02_p14_event_tradeoff.png](file:///D:/Workspace/AegisForge/artifacts/phase14/p1/screenshots/02_p14_event_tradeoff.png)
3. 商店真实精炼（`handle_shop_action("UPGRADE")` + `handle_deck_pick(0)` 生成 `离火焚天斩+`）：[03_p14_shop_upgrade.png](file:///D:/Workspace/AegisForge/artifacts/phase14/p1/screenshots/03_p14_shop_upgrade.png)
4. 第 5 层精英战（千年树妖姥姥 211 HP / 30 ATK）：[04_p14_mid_elite_wave3.png](file:///D:/Workspace/AegisForge/artifacts/phase14/p1/screenshots/04_p14_mid_elite_wave3.png)
5. 第 10 层黑山老妖 Boss 一阶段（490 HP / 42 ATK）：[05_p14_boss_p1.png](file:///D:/Workspace/AegisForge/artifacts/phase14/p1/screenshots/05_p14_boss_p1.png)
6. 第 10 层黑山老妖 Boss 二阶段血月狂暴（187/490 HP + 手牌中真实 `精炼+` 牌 + 灵侍聂小倩首回合回能 `4/3`）：[06_p14_boss_p2.png](file:///D:/Workspace/AegisForge/artifacts/phase14/p1/screenshots/06_p14_boss_p2.png)

---

## 三、如何试玩与一键回滚说明

### 1. 试玩候选平衡版 `rel_p14_balanced_wuxing_v1`
在启动 UE 5.9 编辑器前设置环境变量 `AEGISFORGE_RELEASE_CHANNEL=phase14`，运行时将自动通过 `data/releases/channels/phase14_active_release.json` 加载 `rel_p14_balanced_wuxing_v1`（无需覆盖默认正式版）。

### 2. 一键回滚方案
- **回滚至默认正式版 `rel_m1_copy_aligned_v1`**：设置 `AEGISFORGE_RELEASE_CHANNEL=default`（或直接读取 `data/releases/active_release.json`，该文件从未被修改）。
- **回滚至 Phase 4C 版本 `rel_p4c_mirror_demon_v1`**：取消环境变量或设置 `AEGISFORGE_RELEASE_CHANNEL=phase4b`。
- **回滚候选通道指针**：将 `data/releases/channels/phase14_active_release.json` 的 `active_release_id` 切回 `previous_release_id` (`rel_m1_copy_aligned_v1`)，或执行 `git checkout visual-baseline-approved` 还原视觉与代码基线。

---

## 四、5 份必交报告索引
1. [PHASE14_P1_ROOT_CAUSE_ANALYSIS.md](file:///D:/Workspace/AegisForge/PHASE14_P1_ROOT_CAUSE_ANALYSIS.md)
2. [PHASE14_P1_EVENT_ECONOMY_DESIGN.md](file:///D:/Workspace/AegisForge/PHASE14_P1_EVENT_ECONOMY_DESIGN.md)
3. [PHASE14_P1_BALANCE_AGENT_REPORT.md](file:///D:/Workspace/AegisForge/PHASE14_P1_BALANCE_AGENT_REPORT.md)
4. [PHASE14_P1_SIMULATION_BEFORE_AFTER.md](file:///D:/Workspace/AegisForge/PHASE14_P1_SIMULATION_BEFORE_AFTER.md)
5. [PHASE14_P1_RELEASE_ACCEPTANCE.md](file:///D:/Workspace/AegisForge/PHASE14_P1_RELEASE_ACCEPTANCE.md)
