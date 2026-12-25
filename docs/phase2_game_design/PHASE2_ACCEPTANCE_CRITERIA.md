# PHASE2_ACCEPTANCE_CRITERIA — Phase 2 最终硬性验收标准与诚实交付准绳

> **总则**：Phase 2 验收绝不以“LLM 生成了看起来很专业的长文本”或“脚本退出码为 0”为标准，必须同时交付**经 7 维门禁与配对 CRN 实证的工业级 GDD** 和 **UE 5.9 中可运行、可交互、可回滚的真实游戏实体**。

---

## 一、硬性验收矩阵（全部必过项）

| 验收域 | 编号 | 硬性验收条件 | 必备客观证据 |
|---|---|---|---|
| **GDD 专业度与门禁** | **AC-01** | 产出至少 1 份覆盖 A–I 全部九大支柱的冻结版 `GDD_LIAOZHAI_VS1`（`gdd_spec.json` + 渲染 `GDD.md`） | 文件入库 + `GDDQualityGateReport.passed == True`（`blocker_count == 0`） |
| **GDD 门禁真实性** | **AC-02** | 7 维确定性门禁对故意构造的缺陷（缺失支柱、断链 ID、文案 ×2 vs 内核 ×1.65 漂移、0 费永动机、权重和≠1、概念图冒充实装资产）阻断率为 **100%** | 自动化回归测试日志（退出码 `0`） |
| **单一真源与数值验证** | **AC-03** | 彻底消除 `balance_auditor.py` 与 UE `card_catalog.json` 双源漂移；配对 CRN（每流派 $\ge 200$ 局，固定种子）输出 3 流派改造前后胜率、差值 $\Delta$、标准误与 95% 置信区间，且 0 劫胜率显著收敛至目标带 | 可复现种子与原始 CRN 统计 JSON（含“非真实玩家”免责声明） |
| **治理与审批闭环** | **AC-04** | 全流程经 Phase 1.5 `CopilotOrchestrator` 两阶段 `interrupt()` 审批运行；未经 L4 审批生效目录零写入；审批后篡改候选包任意字段立抛 `APPROVAL_PAYLOAD_MISMATCH`；`O(1)` 回滚至 `parent_release_id` 字节级还原基线 | Trace JSON（含两张审批单、真实 `bundle_sha256`、工具耗时与零泄漏脱敏） |
| **真实 LLM 接入透明性** | **AC-05** | `StructuredLLMProvider` 具备超时/重试/降级至 Stub 能力；真实模型调用记录真实 `model`/`prompt_tokens`/`completion_tokens`/`latency_ms`（若未配置 Key，全报告诚实标 `MOCK_ONLY` 且 `token_usage=null`，严禁伪造） | Benchmark 原始运行日志与 5 任务（BM-1..BM-5）指标统计表 |
| **UE 5.9 实机可玩实体** | **AC-06** | UE 5.9 `L_RiftTable_Main` PIE 成功加载 L4 审批发布的 `release_id`，玩家可抽到并打出新设计卡牌、与重平衡妖魔完成真实回合制战斗至胜负结算，且可反查 `release_id → approval_id → gdd_id` | UE 5.9 Output Log（含 `release_id` & `bundle_sha256` 加载回执、0 Error/Crash）+ PIE 实机截图（若实机未执行则必须诚实标 `NOT_RUN`，不得视为 AC-06 通过！） |
| **工程回归与安全纪律** | **AC-07** | 全量旧测试（Phase 0 + Phase 1 + Phase 1.5 共 205 项）与 Phase 2 新增测试 **100% PASS**；无任何生产后门回归；小步 Git 提交清晰可追溯 | `python -m pytest tests/ -v` 完整输出与 `git log` |

---

## 二、禁止验收话术清单（延续最高工程纪律）

- ❌ 不得以“GDD 由 LLM 评分 95/100”替代 7 维确定性门禁；
- ❌ 不得以“MockUE5Adapter 模拟加载通过”冒充 AC-06 的 UE 5.9 实机 PIE 验收；
- ❌ 不得以“CRN 仿真胜率 54%”宣称“真实玩家留存和体验达标”；
- ❌ 不得以“Nano Banana 概念图生成成功”等同“UE 5.9 已实装美术资源”；
- ❌ 不得在未获得人工明确批准前启动 Phase 2（M1–M5）任何代码编写。
