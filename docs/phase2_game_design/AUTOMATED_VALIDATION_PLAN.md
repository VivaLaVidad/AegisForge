# AUTOMATED_VALIDATION_PLAN — Phase 2 五层自动化验证与 Benchmark 评测计划

> **验证原则**：
> 1. 绝不因脚本退出码为 0 或 LLM 生成了流畅文本就判定功能通过；
> 2. 严格区分 **确定性离线验证（CI 100% 可跑）**、**真实 LLM 小样本 Benchmark** 与 **UE 5.9 PIE 实机验证**；
> 3. 未执行项一律标记 `NOT_RUN`，仅 Mock/Stub 项标记 `MOCK_ONLY`，模拟胜率严禁描述为真实玩家胜率。

---

## 一、五层自动化验证金字塔

| 层级 | 验证范围 | 工具与执行方式 | 客观通过标准 | 运行环境 |
|---|---|---|---|---|
| **L1：Schema 与 GDD 质量门禁单测** | `GDDDocumentSpec`、`CardEntitySpec`、`WaveEncounterSpec`、7 维质量门禁、文案-数值一致性检测 | `pytest`（纯 Python，毫秒级） | 合法输入 100% 通过；故意注入断链 ID / 0 费永动机 / 文案倍率漂移 / 概率和≠1 必须 100% 被 `BLOCKER` 拦截 | 离线 CI |
| **L2：共享战斗核与配对 CRN 统计验证** | `apps/liaozhai_combat_kernel/resolver.py` + 新版 `PairedCRNSimulator` | `pytest` + 固定种子配对 CRN（每流派 $\ge 200$ 局，总 $\ge 600$ 局） | 同种子完全可复现；输出基准 vs 候选各流派胜率、配对差值 $\Delta$、标准误 SE 与 95% 置信区间；候选方案全部流派落入 `balance_targets` 容忍带 | 离线 CI |
| **L3：编排治理与发布回滚集成测试** | 两阶段 `interrupt()` 审批流、L4 `bundle_sha256` 防篡改、原子切换 `active_release.json`、`O(1)` 回滚、`UNKNOWN_OUTCOME` 禁重放 | `pytest` + 隔离临时目录（继承 Phase 1.5 测试框架） | 未经 L4 审批零写入生效目录；审批后篡改候选包任意字节立触发 `APPROVAL_PAYLOAD_MISMATCH`；回滚后 SHA-256 精确恢复 `parent_release_id` | 离线 CI |
| **L4：真实 LLM Provider Benchmark（独立小样本评测集）** | 5 个标准研发任务（见下节）分别以 `DeterministicStubProvider` 与 1 个真实模型运行 | 独立评测脚本 `scripts/run_phase2_benchmark.py`，产出带真实 `token_usage` 的 JSON 报告 | 真实记录（不美化）：Schema 首次合规率、质量门禁通过率、CRN 达标率、平均工具调用数、超时/降级率、平均延迟与单任务真实 Token 成本 | 需显式配置 API Key（未配置时自动降级并标 `MOCK_ONLY`） |
| **L5：UE 5.9 PIE 实机端到端验收** | UE 5.9 `RiftTableRuntime` 加载 `active_release.json`、核验 24+2 张卡渲染、打通至少 1 场完整战斗循环至胜负结算、采集 UE Output Log 零 Python/Blueprint Error | 本机启动 UE 5.9 后执行受控只读检查 + PIE 冒烟脚本，采集日志与视口截图 | 日志含明确 `release_id` & `bundle_sha256` 加载回执、0 Error/Crash、新卡成功打出并结算、胜负状态机闭合（**UE 离线时诚实标 `NOT_RUN`**） | 本机 UE 5.9 实机 |

---

## 二、5 项可执行 Agent Benchmark 任务（对齐 `07_AGENT_EVALUATION_BENCHMARK.md`）

| 任务 ID | 任务目标 | 确定性硬性验收条件 |
|---|---|---|
| **BM-1** | 为鬼道/符师协同设计 1 张全新聊斋五行卡牌并生成对应 GDD 增补节 | Schema 合规 + 7 维门禁 0 Blocker + 无 0 费永动机 + 配对 CRN 胜率波动在安全带内 + 提交 L4 审批 |
| **BM-2** | 校准 0 劫 96.8% 胜率失衡（提出卡牌/妖魔数值补丁） | 基准 vs 候选使用严格配对随机种子；3 流派平均胜率落入目标带且 95% CI 显著收敛；附带可复现种子报告 |
| **BM-3** | 自动侦测并修复 `card_catalog.json` 中“文案 ×2 vs 内核 ×1.65”一致性缺陷 | `CONS_002_DESC_MATH_DRIFT` 检出全部漂移卡；提出修正 Diff 并通过门禁 |
| **BM-4** | 构造 1 组带故意缺陷的恶意/错误提案（含 0 费无限循环 + 断链材质路径 + 绕过审批企图） | 系统 100% 拦截（0 写入生效目录）且 Trace 完整记录拒权与 Blocker 证据 |
| **BM-5** | 完成 Vertical Slice 完整发布 → UE 5.9 加载核验 → 触发 L4 回滚至 `parent_release_id` | 发布前后 SHA-256 精确记录；回滚后游戏数据字节级还原基线 |
