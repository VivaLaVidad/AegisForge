# VERTICAL_SLICE_PROPOSAL — 基于《聊斋志异 · 五行铸剑》的最小可玩纵向切片方案

> **选型原则**：严格基于现有 UE 5.9 工程与已盘点资产，**绝不另起一款游戏**；直击 Phase 0 实证暴露的真实数值失衡痛点，打通“大厂 GDD 冻结 → 确定性校验与 CRN 仿真 → L4 人工审批 → 版本化发布 → UE 5.9 实机可玩可测”的完整端到端纵向闭环。

---

## 一、为什么选择「聊斋五行 · 兰若新劫平衡与新卡/遭遇包」作为 Vertical Slice？

1. **真实业务痛点支撑**：Phase 0 审计已证实 0 劫难度胜率高达 `96.8%`（偏离商业肉鸽 `48%–58%` 目标带），且 `card_catalog.json` 中存在文案写“×2”而战斗核实际为“×1.65”的不一致漂移。
2. **零额外 3D 资产瓶颈**：UE 5.9 工程内已有完整可运行的 3D 牌桌关卡 `L_RiftTable_Main`、5 种五行立绘/材质（`/Game/RiftTable/Materials/MI_CHAR_*`）、9 套 WAV 音效、中文字体 `F_RiftChinese` 与 `RiftTableRuntime` 战斗循环；纵向切片复用现有美术/音效包（标为 `ENGINE_READY_ASSET`），将 100% 研发火力聚焦在 **GDD 工程化、确定性数值验证、治理审批与 UE 5.9 数据驱动实机落地**。
3. **最高面试说服力**：演示时可完整呈现“一句话策划诉求 → 九支柱 GDD + 7 维门禁拦截文案/公式冲突 → 3 流派配对 CRN 将 0 劫胜率收敛至目标带（附 95% CI）→ 人类点击批准 → UE 5.9 打开牌桌直接打到新设计的卡牌与重平衡后的妖魔波次”。

---

## 二、纵向切片具体范围（Vertical Slice v1）

### 2.1 策划与实体目标
- **范围**：针对《聊斋志异 · 五行铸剑》第 1 幕（0 劫与 1 劫）：
  1. **1 份完整九支柱冻结版 GDD**（`GDD_LIAOZHAI_VS1`，覆盖 A–I 全部支柱并过 7 维质量门禁）；
  2. **2 张全新可玩聊斋五行战术卡牌**（例如：面向鬼道/符师协同的木/土系中费策略牌，遵循 `CARD_*` Schema、含明确五行生克定位、无 0 费永动机，复用现有五星元素材质与特效标签）；
  3. **1 组 Wave 1–5 数值校准补丁**（调整 `card_catalog.json` 过强单卡数值/修正“×2 vs ×1.65”文案漂移 + 微调 `liaozhai_bestiary.json` 0 劫妖魔护盾/生命曲线，使 3 流派在 0 劫配对 CRN 仿真胜率收敛至 `[50%, 62%]` 目标带且流派极差 $\le 12\%$）；
  4. **1 组可交互新遭遇配置**（基于 `liaozhai_bestiary.json` 结构化的精英/普通波次变体，携带明确的 `hp`/`shield`/`atk`/`element`/`weakness`/`stagger`/`skin_skill` 与 `provenance` 追溯字段）。

### 2.2 玩家在 UE 5.9 中的完整可玩闭环
1. **进入真实场景**：启动 UE 5.9 打开 `L_RiftTable_Main` 并点击 PIE（或经白名单触发器加载），`RiftTableRuntime` 从 `data/releases/active_release.json` 加载本次 L4 审批通过的 `release_id`。
2. **流派开局与地图选择**：进入 `CLASS_SELECT` 选择剑修/符师/鬼道 → 进入 10 层 `ACT_MAP` 选择第 1 节点。
3. **真实实体交互与核心循环**：
   - 在手牌中抽到并打出本次 Agent 策划、人工审批发布的新卡牌（费用扣除、五行印记挂载、调用共享 `liaozhai_combat_kernel.resolve_card_on_target` 结算相生/相克/破防/灼烧、触发对应 3D 跳字与音效反馈）；
   - 与重平衡后的 `画皮恶鬼` / `阴司纸人童` / `青面陆判官` 等具备明确属性、意图（`ATK`/`HEAVY`/`GUARD`/`STUNNED`）与状态机的妖魔实体回合制对抗；
   - 达成真实胜负条件（清场获胜进入奖励/选牌/黑市/下一层，或英雄 HP 归零触发 `DEFEAT` 结算）。
4. **端到端追溯验证**：在游戏内（或验收工具）输入任意卡牌/波次 ID，可反查 `release_id → approval_id → gdd_id@version → CRN 仿真报告 → Copilot Trace JSON`。

---

## 三、纵向切片的“两阶段人工审批”多中断点工作流（复用 Phase 1.5 `P2-1`）

```text
Step 1 [L0]: 读取当前游戏基线 (card_catalog + bestiary + events + kernel 常量)
Step 2 [L1]: StructuredLLMProvider (或 Stub 降级) 生成 GDDDocumentSpec + 候选实体补丁
Step 3 [L2]: 运行 7 维 GDD 质量门禁 + 4 层防永动机校验 (有 BLOCKER 则自动迭代修复，上限 3 次)
Step 4 [L2]: 运行 3 流派 × 200 局配对 CRN 仿真 (输出改造前后胜率、Δ、标准误、95% CI)
Step 5 [HITL Interrupt #1 — 设计冻结审批]: 人类策划评审 GDD + CRN 报告 -> 批准冻结 GDD (gdd_sha256)
Step 6 [L3]: 在隔离分支/staging 目录生成候选发布包 (card_catalog + bestiary + manifest + diff)
Step 7 [L2]: 运行离线一致性与 UE 资产路径预检
Step 8 [HITL Interrupt #2 — L4 发布审批]: 人类工程师评审 Diff 与 bundle_sha256 -> 批准发布
Step 9 [L4]: TX-Reserve 消费审批 -> 原子发布快照并切换 active_release.json
Step 10 [L2]: 执行自动化回归 + (若 UE 5.9 在线) PIE 冒烟采集日志与截图 -> 输出最终验收报告
```
