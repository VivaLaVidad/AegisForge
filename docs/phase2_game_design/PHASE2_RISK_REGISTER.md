# PHASE2_RISK_REGISTER — Phase 2 技术、数值、安全与 UE5 集成风险登记册

---

## 一、核心风险矩阵与应对/回滚预案

| 风险 ID | 风险类别 | 具体风险描述 | 发生概率 | 影响程度 | 预防与缓解措施 | 触发后的回滚/兜底方案 |
|---|---|---|---|---|---|---|
| **R-01** | **游戏稳定性** | M5 修改 `rift_table_game.py` 加载路径时引入语法/路径错误，导致现有 UE 5.9 游戏无法启动或崩溃 | 中 | **极高** | 1. M1–M4 严格不触碰 `ue5_rift_echoes/`；<br>2. M5 单独提交影响分析获批后再做最小加载器封装（<30 行），且当 `active_release.json` 缺失/损坏时自动降级回退至原基线 JSON。 | `git revert` M5 单独提交，或执行 `design.rollback_release` 切换指针回基线版本。 |
| **R-02** | **数值仿真失真** | CRN 模拟 Bot 策略过于机械（例如不懂最优出牌顺序/保留牌），导致“仿真胜率 52%”与真人实玩难度严重背离 | 高 | 高 | 1. 所有报告强制标注“模拟 Bot 策略口径与 95% CI”，绝不冒充真实玩家胜率；<br>2. 在 GDD 支柱 I 中保留真人试玩检查单，结合双策略 Bot（保守/激进）交叉检验敏感度。 | 调整 `balance_targets` 为宽容区间，并结合真人试玩反馈迭代 Bot 启发式。 |
| **R-03** | **LLM 结构化输出不稳定** | 真实 LLM 产出非法 JSON、幻觉不存在的 `apply_status` 原语或无视数值预算 | 高 | 中 | 1. 强制 Pydantic `extra="forbid"` Structured Output；<br>2. 确定性 7 维质量门禁（硬阻断）+ 最多 3 轮错误反馈自愈；<br>3. 超时/API 异常自动降级到 `DeterministicStubProvider` 或安全终止任务（记录真实错误与 Token 消耗）。 | 失败任务落盘 `FAILED` 且零触碰游戏文件，绝不放行不合规草案。 |
| **R-04** | **Prompt 注入与越权写盘** | 策划需求文本或历史文档夹带 Prompt Injection，诱导 Agent 跳过质量门禁或直接覆盖正式资产 | 中 | **极高** | 1. 安全边界 100% 由 Phase 1.5 确定性 `PolicyEngine` + L4 审批 `bundle_sha256` + `TX-Reserve` 控制；<br>2. 工具白名单与 `Path.resolve().is_relative_to()` 锁死写入目录仅限 `data/releases/`；<br>3. 严禁暴露任意 Shell/Python/蓝图执行工具。 | 拒权落盘 `DENIED` 审计记录，触发安全阻断告警。 |
| **R-05** | **UE 5.9 编辑器离线或端口波动** | 本地开发机未启动 UE 5.9、显存不足或 Remote Control `:30010` 崩溃导致自动化验证卡死 | 高 | 中 | 1. M1–M4 全部基于纯 Python 共享战斗核与离线 JSON 真源，CI 100% 脱离 UE 运行；<br>2. `ue5.verify_release_assets` 区分离线资产清单检查（可跑）与在线 PIE 冒烟（离线时诚实输出 `UE_OFFLINE / NOT_RUN`，超时 30s 熔断，不阻塞发布归档）。 | 保持离线测试绿灯，待人工启动 UE 5.9 后补跑 M5 实机冒烟并补录日志截图。 |
| **R-06** | **API 费用与延迟失控** | Benchmark 或重试循环消耗过多付费 Token | 中 | 中 | 1. 单任务最大重试次数硬上限 `<= 3`、单次请求超时硬上限 `<= 30s`；<br>2. 单元测试 100% 跑 `DeterministicStubProvider`（零费用），真实模型仅在显式开启 Benchmark 时运行并实时记录 `token_usage`。 | 触发每任务调用配额上限 (`TOOL_CALL_LIMIT_EXCEEDED`) 自动熔断。 |
| **R-07** | **双真源再次漂移** | 新增卡牌直接改了旧 `ue5_rift_echoes/RawAssets/card_catalog.json` 而未走版本发布清单 | 中 | 高 | M1 建立一致性回归测试，强制断言基线快照、仿真器加载源与发布校验器指向同一规范化清单。 | CI 回归测试立即红灯阻断合并。 |
