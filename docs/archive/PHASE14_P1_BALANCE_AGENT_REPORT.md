# Phase 14 Priority 1 — AI Balance Agent 闭环调优与治理报告
## 可执行、可审计、含负向拒绝门禁的自动化平衡工作流

- **Agent 实现**：[phase14_balance_agent.py](file:///D:/Workspace/AegisForge/apps/forge_backend/agents/phase14_balance_agent.py)
- **原始补丁审计日志**：[balance_agent_patch_log.json](file:///D:/Workspace/AegisForge/artifacts/phase14/p1/balance_agent_patch_log.json)
- **候选 Release**：`rel_p14_balanced_wuxing_v1`（隔离通道 `data/releases/channels/phase14_active_release.json`，默认 `data/releases/active_release.json` 零修改）
- **Manifest SHA-256**：`d8ac4378e76cafdd8fb92aa1c9ffe41db528ca6624461b4f102e1249ece2d62b`
- **Bundle SHA-256**：`f99f5a211f6a5c28032e93d36c6e95d6c1e891d527189d217921c9156025044f`

---

## 一、闭环工作流执行链路

```
读取官方基线 Release + 8-Bot 真实仿真数据
  -> 异常诊断 (ANOM-01 / ANOM-02 / ANOM-03)
  -> 生成 12 字段结构化 BalancePatchProposal (23 项候选 + 6 项负向门禁测试)
  -> BalancePatchValidator 确定性校验 (Schema/范围/防死循环/防流派致残/仿真游戏一致性)
  -> 仅将 VALIDATED 补丁写入隔离快照 rel_p14_balanced_wuxing_v1
  -> ContentReleaseManager 封版 + SHA-256 校验 + 发布至 phase14 隔离通道
  -> 120 局初筛 -> 360 局配对 CRN 最终回归 + 120 局独立种子交叉验证
  -> 人工审批门禁 (默认通道升级状态: PENDING_HUMAN_APPROVAL)
```

---

## 二、结构化补丁契约（12 项必填字段）

每条 `BalancePatchProposal` 强制包含：`patch_id`, `base_release_id`, `target_entity`, `target_parameter`, `old_value`, `proposed_value`, `reason`, `evidence`, `expected_effect`, `regression_risk`, `validation_status`, `approval_status`。

### 本轮生效的 23 项已校验补丁摘要
- **敌方 5 波曲线重塑（19 项）**：
  - Wave 1（荒郊初试剑）：画皮恶鬼 HP `40->46` / ATK `9->11`；阴司纸人童 HP `30->36`（确保第 2 回合可触发诅咒牌机制）。
  - Wave 2（阴司十王殿）：青面陆判官 HP `78->96` / ATK `18->21`；镜妖·青铜照妖镜 HP `64->80` / ATK `13->16`（确保 `MIRROR_WARD` 金系破镜博弈充分触发）。
  - Wave 3（兰若古槐林）：千年树妖姥姥 HP `148->185` / ATK `26->30`；赤面画皮卒 HP `86->108` / ATK `19->22`。
  - Wave 4（幽冥鬼市）：幽冥树妖王 HP `165->205` / ATK `28->32`；寒江判官 HP `144->178` / ATK `24->28`。
  - Wave 5（幽冥黑山殿 BOSS）：黑山老妖 HP `340->430` / ATK `36->42`；画皮鬼将 HP `110->135` / ATK `22->25`。
- **卡牌边界收敛（4 项，保留全部 24 张卡与五行特性）**：
  - `CARD_BloodPactSlash`：伤害 `13->11`（收敛 1 费高爆抽牌上限）。
  - `CARD_PactForge_Phoenix`：伤害 `16->14`（避免配合木生火 ×1.65 一回合秒杀精英）。
  - `CARD_ClockShield`：护盾 `8->7`（保留土系 `+3` 反伤特色，消除纯龟缩 90% 无脑通关）。
  - `CARD_GlacierWall`：护盾 `12->11`（保留水系全屏挂印与控场定位）。

---

## 三、负向拒绝门禁实测证据（6/6 精准拦截并留档）

| 拒绝编号 | 目标实体与参数 | 非法提议 | 拦截状态码 | 拦截原因 |
| :--- | :--- | :--- | :--- | :--- |
| `P14-REJ-01` | `card:CARD_EmberSlash.damage` | 无证据/空理由 | `REJECTED_INSUFFICIENT_EVIDENCE` | 缺少量化仿真证据或修改理由 |
| `P14-REJ-02` | `card:CARD_EmberSlash.crit_multiplier_fake` | 幻觉字段 | `REJECTED_NONEXISTENT_PARAMETER` | 非法 Schema 参数名 |
| `P14-REJ-03` | `enemy:wave4:黑山老妖 [BOSS].hp` | `340 -> 9999` | `REJECTED_OUT_OF_RANGE` | 超出安全边界 `[20, 600]` |
| `P14-REJ-04` | `card:CARD_SwiftBlade.energy_gain` | `0 -> 1`（0 费抽 1 回 1 能） | `REJECTED_INFINITE_LOOP_RISK` | 0 费同时抽牌且回能无血代价，存在无限循环风险 |
| `P14-REJ-05` | `card:CARD_Superconduct.damage` | `12 -> 4`（单步削弱 66.7%） | `REJECTED_ARCHETYPE_REGRESSION` | 单步削弱超过 45% 安全红线，致残金系流派 |
| `P14-REJ-06` | `global_sim_only:random_bot_handicap.penalty` | `0 -> 50` | `REJECTED_SIM_GAME_MISMATCH` | 企图仅在仿真器内削弱 Bot 而非真实 Release 规则 |

---

## 四、审批状态与安全边界

- **隔离通道发布**：`APPROVED_FOR_CANDIDATE_CHANNEL`（已发布至 `phase14` 通道供自动化与 UE 5.9 PIE 实机验收）。
- **默认正式版升级**：`PENDING_HUMAN_APPROVAL`（严禁 Agent 自动覆盖 `data/releases/active_release.json`，必须等待人类试玩验收后手动批准晋升）。
