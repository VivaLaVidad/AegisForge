# Phase 15 — 产品复核、问题优先级与 Stage B 设计冻结
## 《聊斋志异·五行铸剑》精品 Roguelike 产品跃迁规范

- **基线提交**：`dd8f4c8`（Phase 14 P1 成果）
- **当前分支**：`feature/phase15-product-quality`
- **视觉基线**：`visual-baseline-approved`（`d81a44a`，143/143 不可变资产 SHA-256 校验通过）
- **候选 Release**：`rel_p15_product_quality_candidate_v1`（隔离通道 `phase15`，默认 `active_release.json` 保持 `rel_m1_copy_aligned_v1` 零改动）

---

## 一、Stage A：Phase 14 复核结论与产品问题排序

基于 Phase 14 360 局配对 CRN 数据与源码只读复核：
- **水系专精 100.0% 胜率（9/9, Wilson 95% CI `[0.7009, 1.0000]`）原因**：`CARD_FrostJar`（1 费 4 伤 + 5 盾 + 寒渊 `-30%` 敌攻）兼具防御、减伤与挂印，配合金生水 `+1` 能量回流形成低风险永动；样本量 `n=9` 仍偏小，需在本阶段收敛其护盾/减伤节奏。
- **Expert Bot 95.6% 胜率原因**：高频抓取 `CARD_SwiftBlade`（370 次）+ `CARD_EmberSlash`（336 次）+ `CARD_FrostJar`（318 次）+ `CARD_Superconduct+`（165 次），依赖“0 费过牌 + 寒渊减攻 + 破盾爆发”通用解。
- **Random Bot 2.2%（1/45）**：符合预期策略差距，无系统性作弊惩罚；商店/奇遇/篝火均已通过真实运行时接口修改牌组与资源。

### 产品问题优先级表（Evidence → Root Cause → Player Impact → Proposed Fix → Validation）

| 优先级 | 问题 | Evidence → Root Cause → Player Impact → Proposed Fix → Validation |
| :---: | :--- | :--- |
| **P0** | 黑山老妖 Boss 缺少可学习循环与破阵窗口 | **Evidence**: `rift_table_game.py` 中 Boss 仅按偶数回合放 `HEAVY` 与半血切换二阶段。**Root Cause**: 缺少明确意图循环与破阵反制窗口。**Player Impact**: Boss 战更像高血量木桩，策略记忆点不足。**Proposed Fix**: 设计 P1/P2 三段式可学习循环（`幽冥鬼爪 -> 黑山镇岳蓄力 -> 招魂破阵窗口`），蓄力回合受金/克制破防触发**虚弱破阵（+35% 易伤并打断重击）**。**Validation**: 单元测试 + UE5 PIE 实机 P1/P2 验证。 |
| **P1** | 水系过强与五行流派节奏趋同 | **Evidence**: 水系 `9/9 (100%)`，`CARD_FrostJar` 在 3 种 Bot 中均居 Top 3。**Root Cause**: 水系同时拥有高盾+减攻+回能；金/木/火/土在非相生回合缺少差异化战术反馈。**Player Impact**: 玩家倾向无脑抓 `FrostJar` 走通用解。**Proposed Fix**: 适度收敛 `CARD_FrostJar` 护盾 `5->4`，强化金系连击破甲、火系灼烧引爆、土系蓄势反震、木系缠绕控场。**Validation**: 配对 CRN 仿真 + 5 流派分布检验。 |
| **P1** | 十层地图波次重复度偏高 | **Evidence**: 10 层仅映射 5 套固定 `WAVES_CONFIG`，同层体验趋同。**Root Cause**: 缺少层间专属压力词缀与敌方组合微调。**Player Impact**: 中期第 3–8 层节奏平淡。**Proposed Fix**: 为 1–10 层赋予明确层间主题与压力递进（如第 2 层纸人诅咒压力、第 4 层镜妖反伤测试、第 6 层双妖协同、第 8 层精英守门）。**Validation**: 10 层遍历测试 + PIE 实机验证。 |
| **P1** | 缺少自动化 Game QA Agent 与 Content Agent 闭环 | **Evidence**: 目前仅完成视觉 SHA-256 防火墙，缺少针对 UI 遮挡、字体、贴图、角色消失的自动化 QA 检测与可审计资产生产台账。**Root Cause**: Agent 工程停留在数值平衡单点。**Player Impact**: 难以作为完整 AI Agent 游戏研发工程作品集展示。**Proposed Fix**: 实现 `phase15_qa_agent.py`（关联截图/日志/版本检测 UI 与视觉异常）与 `phase15_content_agent.py`（需求→规范→生产/校验→UE5 导入→归档完整台账）。**Validation**: 自动化测试 + 真实运行产出 JSON 报告。 |
| **P2** | 真人试玩体系尚未建立 | **Evidence**: `HUMAN_PLAYTESTED = NOT_VERIFIED`。**Root Cause**: 缺少标准化试玩任务与记录模板。**Player Impact**: 无法收集真实玩家规则理解成本与爽感反馈。**Proposed Fix**: 在 `PHASE15_ACCEPTANCE_AND_LIMITATIONS.md` 中提供 3 名未参与开发玩家的标准化试玩任务与记录模板（未实际执行前严格标记 `NOT_VERIFIED`）。**Validation**: 模板完整性检查。 |

---

## 二、Stage B：冻结游戏核心设计目标

1. **五行策略身份冻结**：
   - **金（破甲连击）**：针对敌方护盾与 `MIRROR_WARD` 镜妖，打出破甲与 `VULNERABLE` 易伤窗口。
   - **木（藤蔓滋养）**：挂 `[木印]` 持续触发回血滋养，并为【木生火】提供高倍率引爆基底。
   - **水（寒渊控场）**：通过 `FROST`（`-30%` 敌攻）化解高伤重击，配合【金生水】精确回能，而非无脑叠盾。
   - **火（业火引爆）**：叠加灼烧层数并通过 `IgniteDouble` / 【木生火】集中引爆，以高攻换取爆发。
   - **土（厚土反震）**：护盾叠加 + `EARTH` 防御自动附带 `+3` 荆棘反伤 + `ShieldSlam` 防转攻。
2. **保护红线**：绝不修改 `apps/liaozhai_combat_kernel/resolver.py`、143 项视觉基线资产、`active_release.json` 及用户原有 4 个未提交文件。
