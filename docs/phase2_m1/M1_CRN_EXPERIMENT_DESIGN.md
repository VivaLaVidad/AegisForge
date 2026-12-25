# M1-5 配对 CRN 仿真实验设计 (`M1_CRN_EXPERIMENT_DESIGN.md`)

- **核心实现**：
  - `apps/forge_backend/game_data/balance/crn_simulator.py`（提交 `9c7da76`）
  - `apps/forge_backend/game_data/balance/statistics.py`（提交 `b668b6d`）
- **版本标识**：`simulator_version = "m1-paired-crn-v1"`，`policy_version = "heuristic-greedy-explore22-v1"`
- **状态**：`PASS`

---

## 1. 旧版 `balance_auditor.py` CRN 实现的结构性缺陷

经实读 `apps/forge_backend/services/balance_auditor.py:56,88-91,115,145,160,329,356`，旧版虽声称使用 Common Random Numbers（CRN），但存在三大统计缺陷：
1. **单流去同步（Stream Desynchronization）**：整局仅用 1 个 `random.Random(seed + r_i * 7919)` 串行服务“随机抽流派 → 波次事件 → 洗牌 → 探索决策 → 战后选卡”。一旦处理组/不同流派在第 1 波多抽 1 张牌或少打 1 回合，后续所有波次的随机数序列全部错位，CRN 配对退化为独立采样。
2. **未按三流派全配对**：每局 `rng.choice(["SWORD", "TALISMAN", "GHOST"])` 导致三流派样本量随机不等且无法做同种子配对差值分析。
3. **无置信区间与难度层级支持**：仅输出点估计胜率，且写死 0 劫（`hp_scale=1.0`），未覆盖 `liaozhai_systems.py:68-75` 的 0–5 劫真实难度曲线。

---

## 2. M1 同步事件分流配对 CRN 架构 (`SubstreamRNGFactory`)

对每个配对编号 `pair_index ∈ [0, N-1]`，通过 SHA-256 派生彼此完全隔离的确定性子流：

```text
seed(stream_key) = int.from_bytes(
    SHA256(f"{SIMULATOR_VERSION}:{master_seed}:{pair_index}:{stream_key}")[:8],
    "big"
)
```

| 子流键 (`stream_key`) | 对应随机事件 | 同步隔离效果 |
|---|---|---|
| `encounter:wave1_companion` / `encounter:wave3_energy` | 第 2 波助战与第 4 波能量上限事件 | 同一 `pair_index` 下三流派与 A/B 处理组经历完全相同的助战/能量事件 |
| `reward:w{wave_idx}` | 每波胜利后卡牌三选一/抽取 | 某流派在前一波洗牌次数不同，绝不漂移下一波奖励 |
| `shuffle:w{wave_idx}:s{shuffle_idx}` | 第 `wave_idx` 波第 `shuffle_idx` 次洗牌 | 每波洗牌序列严格按波次与洗牌序号独立绑定 |
| `policy:w{wave_idx}:t{turn_idx}:k{step_idx}` | 策略 ε-探索（`exploration_rate=0.22`） | 第 1 回合多出 1 张 0 费牌绝不偏移第 2 回合决策 |
| `enemy:w{wave_idx}:t{turn_idx}` | 敌方意图钩子 | 为后续随机意图扩展预留确定性子流 |

---

## 3. 样本量规划与统计检验公式

1. **最小样本量推导 (`recommended_sample_size`)**：
   - 在最坏情形二项方差 $p = 0.5$ 下，为使 95% CI 半宽 $h \le 0.05$：
     $$n \ge \left\lceil \frac{z_{0.975}^2 \cdot p(1-p)}{h^2} \right\rceil = \left\lceil \frac{1.959964^2 \times 0.25}{0.05^2} \right\rceil = 385$$
   - 故 M1 标准实验采用 **`N = 400` 组三流派配对三元组（共 `1,200` 局）**，单流派 95% CI 最坏半宽 `< 4.9%`，整体半宽 `< 2.9%`。
2. **单组胜率置信区间 (`wilson_ci`)**：采用精确 Wilson Score 95% CI，避免正态近似在边界 $p \to 0$ 或 $p \to 1$ 溢出 $[0, 1]$ 或产生零宽假象。
3. **连续指标与配对差值检验 (`summarize_continuous`, `paired_difference_ci`)**：
   - 对配对差值 $d_i = x_i - y_i$ 计算样本均值 $\bar{d}$、Bessel 样本标准差 $s_d$、配对标准误 $\text{SE}_{\text{paired}} = s_d / \sqrt{n}$ 及双尾 Student-$t$ 95% CI（`df=1..30` 查精确表，`df>30` 用 4 阶 Cornish-Fisher 展开，精度 `< 1e-6`）；
   - 同时计算未配对标准误 $\text{SE}_{\text{unpaired}} = \sqrt{(s_x^2 + s_y^2)/n}$ 与实证 **CRN 方差缩减比**：
     $$\text{VR} = 1 - \frac{\text{SE}_{\text{paired}}^2}{\text{SE}_{\text{unpaired}}^2}$$

---

## 4. 仿真策略假设与适用边界（强制披露）

- **策略模型**：固定启发式贪心策略（`heuristic-greedy-explore22-v1`），按伤害/护盾/相生×1.65/相克×1.55/弱点×1.25 打分并以 22% 概率随机探索。
- **数据与内核**：直接调用 `CanonicalGameDataLoader`（`release:rel_m1_copy_aligned_v1`）与共享 `apps/liaozhai_combat_kernel/resolver.py`，流派与 0–5 劫倍率严格对照 `liaozhai_systems.py:20-75`。
- **绝对不宣称**：本仿真结果是**工程数值对照与回归指标**，**不能直接等同于真实人类玩家的胜率、上手爽感、策略深度或留存表现**（真实玩家会规划保留牌、斩杀线与长线构筑，而贪心 Bot 对鬼道卖血/延时灼烧存在明显策略短板）。
