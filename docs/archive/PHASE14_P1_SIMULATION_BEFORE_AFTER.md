# Phase 14 Priority 1 — 8 策略配对 CRN 仿真前后对比报告
## `rel_m1_copy_aligned_v1` (Before) vs `rel_p14_balanced_wuxing_v1` (After)

- **评估基准源码**：[phase14_eight_bot_benchmark.py](file:///D:/Workspace/AegisForge/apps/forge_backend/game_data/balance/phase14_eight_bot_benchmark.py)
- **原始仿真数据**：
  - Before 360 局：[final_before_rel_m1_360.json](file:///D:/Workspace/AegisForge/artifacts/phase14/p1/final_before_rel_m1_360.json)
  - After 360 局：[final_after_rel_p14_360.json](file:///D:/Workspace/AegisForge/artifacts/phase14/p1/final_after_rel_p14_360.json)
  - 配对 CRN 差值与 95% CI：[final_paired_crn_comparison_360.json](file:///D:/Workspace/AegisForge/artifacts/phase14/p1/final_paired_crn_comparison_360.json)
  - 独立种子 120 局交叉验证：[independent_seed_crosscheck_120.json](file:///D:/Workspace/AegisForge/artifacts/phase14/p1/independent_seed_crosscheck_120.json)
- **实验设计**：8 策略 × 45 配对种子（`2026100..2026144`，3 流派均衡覆盖）= **360 局 Before + 360 局 After**；额外执行 **120 局独立随机种子（`3099000..3099014`）** 防止过拟合。所有 Bot 均通过真实 `RiftTableRuntime` 与真实 `handle_shop_action()` / `handle_deck_pick()` 运行，零隐藏信息。

---

## 一、核心技能梯度对比（Skill Gradient）

| 核心指标 | Before (`rel_m1_copy_aligned_v1`, 360 局) | After (`rel_p14_balanced_wuxing_v1`, 360 局) | 独立种子交叉验证 (`seed=3099000`, 120 局) |
| :--- | :---: | :---: | :---: |
| `random_bot` 10 层通关率 | **100.0%** | **2.2%** | **0.0%** |
| `basic_bot` 10 层通关率 | **100.0%** | **60.0%** | **60.0%** |
| `expert_bot` 10 层通关率 | **100.0%** | **95.6%** | **86.7%** |
| 技能梯度 (`expert - random`) | **0.0%**（完全失效） | **+93.3%** | **+86.7%** |
| 技能梯度 (`expert - basic`) | **0.0%**（完全失效） | **+35.6%** | **+26.7%** |

---

## 二、8 策略全维度 Before / After 配对 CRN 对比表（360 vs 360）

| 策略 Bot | Before 通关率 | After 通关率 | 配对 CRN Δ (95% CI) | After 单场战斗胜率 | After Boss 胜率(抵达后) | After 结算生命 / 上限 | After 总回合 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `random_bot` | 100.0% | **2.2%** | **-97.8%** `[-1.02, -0.93]` | 67.7% | 100.0% (1/1) | 1.5 / 88.8 | 10.8 |
| `aggressive_bot` | 100.0% | **13.3%** | **-86.7%** `[-0.97, -0.77]` | 83.7% | 60.0% | 9.1 / 92.9 | 14.2 |
| `basic_bot` | 100.0% | **60.0%** | **-40.0%** `[-0.54, -0.26]` | 90.6% | 75.0% | 39.4 / 92.2 | 16.4 |
| `defensive_bot` | 100.0% | **66.7%** | **-33.3%** `[-0.47, -0.19]` | 92.0% | 88.2% | 48.7 / 96.6 | 19.5 |
| `hybrid_build_bot` | 100.0% | **80.0%** | **-20.0%** `[-0.32, -0.08]` | 95.5% | 85.7% | 51.5 / 92.9 | 13.0 |
| `economy_bot` | 100.0% | **84.4%** | **-15.6%** `[-0.26, -0.05]` | 96.5% | 95.0% | 54.6 / 92.5 | 13.6 |
| `element_specialist_bot` | 100.0% | **88.9%** | **-11.1%** `[-0.20, -0.02]` | 97.5% | 88.9% | 64.2 / 92.7 | 14.1 |
| `expert_bot` | 100.0% | **95.6%** | **-4.4%** `[-0.11, +0.02]` | 99.0% | 97.7% | 69.0 / 93.0 | 13.7 |

### 关键体验解读
1. **不再出现“通关血量高于初始血量”的膨胀奇观**：Before 阶段所有策略通关均剩 `121–135 HP`；After 阶段最大生命严格收敛于 `88.8–96.6 HP`，基础玩家通关余血约 `39.4 HP`，高阶玩家余血约 `54.6–69.0 HP`，全程保持真实血线张力。
2. **盲目猛攻与纯龟缩均受惩罚**：无视敌方意图的 `aggressive_bot`（13.3%）会在中后期精英/镜妖/重击下暴毙；纯龟缩的 `defensive_bot`（66.7%，19.5 回合）节奏拖沓且存在翻车风险；重视经济/构筑/五行联动的玩家则获得显著正反馈（80.0%–95.6%）。

---

## 三、五行专精 5 流派可行性验证（`element_specialist_bot`, 45 局均衡覆盖）

| 五行主修流派 | 样本数 | 通关数 | 通关率 | 95% Wilson CI | 可行性评估 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **木行 (`WOOD`)** | 9 | 8 | **88.9%** | `[0.5650, 0.9801]` | 优秀（挂印+滋养+木生火） |
| **火行 (`FIRE`)** | 9 | 8 | **88.9%** | `[0.5650, 0.9801]` | 优秀（灼烧连燃+高爆发） |
| **土行 (`EARTH`)** | 9 | 8 | **88.9%** | `[0.5650, 0.9801]` | 优秀（厚土护盾+反震+盾击） |
| **金行 (`METAL`)** | 9 | 7 | **77.8%** | `[0.4526, 0.9368]` | 良好（破甲+破镜妖护盾） |
| **水行 (`WATER`)** | 9 | 9 | **100.0%** | `[0.7009, 1.0000]` | 优秀（寒渊减攻+金生水回能） |

> 五行 5 个主修方向全部具备 **77.8%–100.0%** 的完整通关可行性，无任何“废流派”。

> **诚实声明**：本报告数据全部来自真实 `RiftTableRuntime` 的确定性自动化仿真，不等同于真人试玩体验（`HUMAN_PLAYTESTED = NOT_VERIFIED`）。
