# 多策略 Paired CRN 评测与退化门禁报告（RT-07 — CRN Evaluation）

- **权威评测内核**：直接复用 `apps/forge_backend/game_data/balance/phase14_eight_bot_benchmark.py`（在真实 10 层 `RiftTableRuntime` + `d2_balance=True` 难度曲线上运行，零平行规则重写）
- **原 mini-CRN 降级**：`run_paired_crn_kernel_eval()` 已显式标记 `eval_tier = "FAST_SANITY_EVAL"` 与 `authoritative_for_balance_approval = False`，仅用于冒烟，不得用于正式平衡审批（`P7-01` 验证通过）。
- **原始证据产物**：`artifacts/phase6_7_verification/crn_8bot_full_summary.json`、`artifacts/logs/phase6_7_green_targeted.log`
- **裁决状态**：**`VERIFIED`**

---

## 一、正向候选补丁 8 策略 `full_crn` 实测（`CARD_ClockShield.shield: 7 -> 8`）

- **样本量与共享种子**：8 策略 × 10 共享种子（`base_seed = 2026100`）× 双臂（Baseline vs Candidate）= **160 局真实 10 层完整对局**，总耗时 `23.649s`，`seed_set_hash = 9aefc3fbc1dd87d676748901dc84d5dd0ae66fe875fbe093fe376b78b5ccc35c`。
- **门禁裁决**：**`CRN_GATE_PASSED`**

| 策略（Bot Policy） | Baseline 10层通关率 (95% Wilson CI) | Candidate 10层通关率 | Paired Delta (95% CI) | Baseline 结束均值 HP | Candidate 结束均值 HP |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `random_bot` | `50.0%` `[0.2366, 0.7634]` | `30.0%` | `-20.0%` `[-0.592, 0.192]` | `54.1` | `26.6` |
| `basic_bot` | `100.0%` `[0.7225, 1.0000]` | `100.0%` | `0.0%` `[0.0, 0.0]` | `119.3` | `117.9` |
| `aggressive_bot` | `100.0%` `[0.7225, 1.0000]` | `100.0%` | `0.0%` `[0.0, 0.0]` | `121.2` | `119.9` |
| `defensive_bot` | `90.0%` `[0.5958, 0.9821]` | `80.0%` | `-10.0%` `[-0.296, 0.096]` | `115.1` | `97.1` |
| `economy_bot` | `100.0%` `[0.7225, 1.0000]` | `100.0%` | `0.0%` `[0.0, 0.0]` | `121.5` | `120.3` |
| `element_specialist_bot` | `100.0%` `[0.7225, 1.0000]` | `100.0%` | `0.0%` `[0.0, 0.0]` | `119.4` | `121.5` |
| `hybrid_build_bot` | `100.0%` `[0.7225, 1.0000]` | `100.0%` | `0.0%` `[0.0, 0.0]` | `120.2` | `120.0` |
| `expert_bot` | `100.0%` `[0.7225, 1.0000]` | `100.0%` | `0.0%` `[0.0, 0.0]` | `119.9` | `121.2` |

*(诚实备注：在当前 D5.1 剑胚四相版本下，通过 `AEGISFORGE_RELEASES_ROOT` 独立加载 `rel_p15` 快照跑 `d2_balance=True` 时，中高级策略 10 层通关率偏高（80%–100%），因此本门禁不预设未经校准的硬性绝对排序，而是采用相对同种子 Baseline 的配对退化阈值，如实记录该观测现象。)*

---

## 二、真实破坏性负向控制测试（Negative Control）

- **破坏性补丁**：将全部波次敌人攻击力 `atk × 3` 且生命值 `hp × 2`（在真实 `RiftTableRuntime` 上运行 `fast_gate`，4 策略 × 6 共享种子 = 48 局）。
- **门禁实测结果**：**`CRN_REGRESSION_BLOCKED`**
- **触发原因**：
  - `MEAN_POLICY_CLEAR_RATE_COLLAPSE: mean_delta=-0.4583`
  - `BATTLE_WIN_RATE_COLLAPSE(random_bot): 0.8889 -> 0.2500 (delta=-0.6389)`
- **端到端阻断实证（`P7-05`, `P7-06`）**：当 `UnifiedBalanceClosedLoop` 触发 `CRN_REGRESSION_BLOCKED` 时，请求直接进入 `TERMINAL_FAILURE`，**HITL 审批调用次数严格 = `0`**，**Candidate Release 发布次数严格 = `0`**。
