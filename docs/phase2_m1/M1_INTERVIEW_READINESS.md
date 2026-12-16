# M1 技术面试答辩与工程亮点指南 (`M1_INTERVIEW_READINESS.md`)

面向中国大陆 **AI Agent 应用工程师 / AI 游戏工具链工程师 / 大模型应用后端** 校招与社招技术面试，提炼 Phase 2 M1 最经得起追问的 5 个硬核工程问题与诚实边界话术。

---

## 1. 为什么不能只看 `FIELD_DIFF_COUNT=0` 就说没有双真源？

- **追问陷阱**：“你审计的时候两份数据字段都一样，为什么还要花精力重构加载器？”
- **标准工程回答**：字段值偶然一致不等于单一数据源（Single Source of Truth）。此前 `card_art_renderer.py` 内嵌 396 行硬编码字典、`balance_auditor.py` 引用它、`copilot/tools.py` 又去读 `ue5_rift_echoes/`。一旦策划或 Agent 改了 JSON，仿真和渲染就会静默分叉。M1 将后端全部消费方统一收口到 `CanonicalGameDataLoader`，由 `active_release.json` 驱动并做全文件 SHA-256 强校验（损坏时 Fail-Closed 抛 `CanonicalDataSourceError`，绝不静默回退旧数据）。

## 2. 你们怎么保证游戏配置发布不会出现“半发布”或读并发撕裂？

- **追问陷阱**：“直接覆盖一个 JSON 文件不行吗？如果写到一半进程崩了怎么办？”
- **标准工程回答**：直接覆写会导致读端读到截断 JSON 或新旧文件混搭。M1 实现了四层保护：
  1. **不可变目录快照**：草稿先写 `.staging.<id>.<uuid>/` 并逐文件 `os.fsync`，完成后原子重命名；
  2. **OS 级排他锁**：切换前用 `os.open(..., O_CREAT | O_EXCL)` 获取锁，并发冲突明确报 `ReleaseConflictError`；
  3. **单提交点顺序**：先封存目标快照 `manifest.json`（`PUBLISHED` + `manifest_sha256`），再对 `active_release.json` 做同目录临时文件 `fsync + os.replace`；这样并发读端要么完整读旧版本，要么完整读已封存新版本；如果切指针抛错，自动回退 `manifest.json` 到 `APPROVED`；
  4. **诚实边界**：明确区分单机 NTFS `os.replace` 与多机分布式部署（多机需迁至 DB CAS/分布式锁，Windows 不支持 POSIX 目录 `fsync`）。

## 3. 旧版 CRN 仿真哪里有问题？你怎么证明新配对 CRN 真的有效？

- **追问陷阱**：“你们用了同一个随机种子跑前后对比，这不就是 CRN 吗？”
- **标准工程回答**：单流 `random.Random(seed)` 在卡牌肉鸽里是**伪 CRN**——只要处理组或某流派在第 1 波多抽 1 张牌触发一次额外洗牌，后面第 2–5 波的洗牌、奖励和探索随机数就全错位了（Stream Desynchronization）。M1 设计了 `SubstreamRNGFactory`，用 `SHA-256(version:master_seed:pair_index:stream_key)` 为每次洗牌、每波奖励、每回合探索分配彼此独立的子流。实测在 3 劫 `hp_scale=1.15` vs `1.0` 的 `N=400` 实验中，方差缩减比高达 **83.4%（胜率）~ 93.9%（残血）**，等效节省 **6×~16×** 仿真样本量！

## 4. 你们怎么证明“52% 胜率”的旧宣称有问题？模拟胜率能代表玩家体验吗？

- **追问陷阱**：“你们算出 3 劫胜率 48.92%，那说明你们游戏 3 劫非常平衡好玩吧？”
- **标准工程回答**：**绝对不能这么说！** 第一，实证重跑暴露了历史“0 劫 52%”已过时——在共享战斗核下 0 劫 Bot 胜率是 `96.17% [94.92%, 97.11%]`，3 劫才是 `48.92% [46.10%, 51.74%]` 且三流派差距高达 `27.75%`；第二，仿真反映的是固定启发式贪心 Bot 在 5 波抽象循环中的数值表现，贪心 Bot 不会像人类玩家那样规划鬼道卖血斩杀线或跨回合留牌，因此仿真只用于发现数值异常、回归监控与补丁方向对比，不能替代真实玩家 Playtest。

## 5. 为什么做 Schema 还要额外做确定性规则校验器？

- **标准工程回答**：Schema 只验证单条记录的语法、类型、枚举与范围（例如拦住 `THORNS_6`、误名 `hp_cost` 或注入字段 `git_branch_override`），无法验证跨实体不变量与语义漂移。M1 在 `rules.py` 中把跨实体约束（初始牌组引用完整、波次连续）和**公式-文案一致性静态扫描**做成确定性规则，直接抓出 7 张卡共 9 处 `×2` / `+10盾` / `回8血` 与 `resolver.py` 的真实偏差，同时精准放行 `CARD_EarthQuake` 的合法 `破防值×2`（`break_power=2`）。
